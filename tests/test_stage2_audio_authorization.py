"""Synthetic-audio provenance and recovery; the transcription provider is injected."""

import asyncio
import hashlib
import json
import os
import selectors
import sys
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from grp_app.agents.investigation import AgentInvestigator
from grp_app.db.repositories.discovery import synthetic_context_is_current
from grp_app.db.repositories.executions import DurableBudget
from grp_app.db.repositories.tickets import register_submission
from grp_app.providers.openrouter import (
    AsyncOpenRouter,
    PrivacyDenied,
    ProviderFailure,
    SyntheticFixturePolicy,
)
from grp_app.storage.local import StoredFile
from grp_app.tools.registry import ControlledTools, ToolContext
from grp_app.runtime.authorization import SyntheticRunSelector
from grp_app.agents.supervisor.orchestration import SupervisorExecutor


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
@pytest.mark.parametrize(
    ("fixture_id", "content_type", "extension", "digest_constant"),
    [
        ("water_guntur_en", "audio/wav", "wav", "SYNTHETIC_GUNTUR_AUDIO_SHA256"),
        ("water_guntur_webm_en", "audio/webm", "webm", "SYNTHETIC_GUNTUR_WEBM_SHA256"),
    ],
)
def test_audio_requires_pinned_bytes_and_signed_transcript_across_restart(
    monkeypatch, fixture_id, content_type, extension, digest_constant
):
    async def exercise():
        conn = await psycopg.AsyncConnection.connect(
            host="127.0.0.1",
            port=55435,
            dbname="grp_dev",
            user="grp_app",
            password=os.environ["GRP_STAGE2_TEST_PASSWORD"],
            row_factory=dict_row,
        )

        class Pool:
            @asynccontextmanager
            async def connection(self):
                yield conn

        class Storage:
            content = b"synthetic audio bytes"

            def read(self, key):
                assert key == audio.key
                return self.content

        class Guard:
            def __init__(self):
                self.lock = asyncio.Lock()
                self.conn = conn

        calls = []
        model_requests = []

        def handler(request):
            calls.append(request.url.path)
            if request.url.path.endswith("chat/completions"):
                model_requests.append(json.loads(request.content))
                return httpx.Response(
                    200, json={"choices": [{"message": {"content": '{"title":"Synthetic"}'}}]}
                )
            assert json.loads(request.content)["input_audio"]["format"] == extension
            return httpx.Response(200, json={"text": "Synthetic water pipe report", "model": "stt"})

        try:
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,is_active)
                   SELECT user_type_id,'Synthetic audio',true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id"""
            )
            citizen = (await cur.fetchone())["user_id"]
            audio = StoredFile(
                "audio/" + uuid4().hex + "." + extension,
                "synthetic." + extension,
                content_type,
                21,
                "AUDIO",
            )
            ticket = await register_submission(
                conn,
                user_id=citizen,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"synthetic audio submission").digest(),
                description=None,
                language="en",
                source_channel="WEB",
                input_mode="VOICE",
                audio=audio,
                evidence=None,
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (ticket.ticket_id,)
            )
            run_id, token = (await cur.fetchone())["run_id"], uuid4()
            policy = SyntheticFixturePolicy(bytes([11]) * 32)
            monkeypatch.setattr(
                "grp_app.providers.openrouter." + digest_constant,
                hashlib.sha256(Storage.content).hexdigest(),
            )
            signature = policy.issue_marker(run_id, ticket.ticket_id, citizen, fixture_id)
            await conn.execute(
                "UPDATE grp.ai_runs SET input_data=%s WHERE run_id=%s",
                (
                    Jsonb(
                        {
                            "synthetic_fixture": {
                                "fixture_id": fixture_id,
                                "signature": signature,
                            }
                        }
                    ),
                    run_id,
                ),
            )
            storage = Storage()
            selector = SyntheticRunSelector(Pool(), policy, storage)
            assert await selector(only_run_id=run_id) == run_id
            cur = await conn.execute(
                """SELECT r.status,t.raw_text FROM grp.ai_runs r
                   JOIN grp.tickets t ON t.ticket_id=r.ticket_id WHERE r.run_id=%s""",
                (run_id,),
            )
            assert await cur.fetchone() == {"status": "PENDING", "raw_text": None}
            assert storage.read(audio.key) == Storage.content
            storage.content = b"tampered audio"
            assert await selector(only_run_id=run_id) is None
            storage.content = Storage.content
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                   lease_until=clock_timestamp()+interval '2 minutes' WHERE run_id=%s""",
                (token, run_id),
            )
            scope, guard = ToolContext(run_id, ticket.ticket_id, "test", token), Guard()
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda request: httpx.Response(400))
            ) as failed_client:
                failed_provider = AsyncOpenRouter(failed_client, "test-key", "model", "stt", policy)
                failed_registry = type("Registry", (), {"provider": failed_provider})()
                failed_executor = SupervisorExecutor(Pool(), policy, failed_registry, None, storage)
                with pytest.raises(ProviderFailure):
                    await failed_executor._context(
                        scope, DurableBudget(Pool(), scope, guard), guard
                    )
                cur = await conn.execute(
                    """SELECT t.raw_text,
                              (SELECT count(*) FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id AND a.file_url=%s) AS attachments
                       FROM grp.tickets t WHERE t.ticket_id=%s""",
                    (audio.key, ticket.ticket_id),
                )
                assert await cur.fetchone() == {"raw_text": None, "attachments": 1}
                assert storage.read(audio.key) == Storage.content
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
                registry = type("Registry", (), {"provider": provider})()
                executor = SupervisorExecutor(Pool(), policy, registry, None, storage)
                budget = DurableBudget(Pool(), scope, guard)
                context = await executor._context(scope, budget, guard)
                assert context.transcript == "Synthetic water pipe report" and len(calls) == 1
                assert await synthetic_context_is_current(conn, scope, context)
                recovered = await executor._context(scope, budget, guard)
                assert recovered == context and len(calls) == 1
                finding, _ = await AgentInvestigator(provider).investigate(
                    context,
                    "grievance_intake",
                    ControlledTools(Pool()).for_agent("grievance_intake", scope),
                    [],
                    budget,
                    Output,
                )
                assert finding.agent == "grievance_intake"
                assert model_requests[0]["messages"][1]["content"] == "Synthetic water pipe report"
                await conn.execute(
                    "UPDATE grp.ai_runs SET status='PENDING' WHERE run_id=%s", (run_id,)
                )
                assert await selector(only_run_id=run_id) == run_id
                await conn.execute(
                    "UPDATE grp.ai_runs SET status='RUNNING' WHERE run_id=%s", (run_id,)
                )
                await conn.execute(
                    "UPDATE grp.tickets SET raw_text='altered transcript' WHERE ticket_id=%s",
                    (ticket.ticket_id,),
                )
                with pytest.raises(PrivacyDenied):
                    await executor._context(scope, budget, guard)
                assert len(calls) == 2
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_consented_audio_transcription_persists_without_fixture_marker():
    from grp_app.providers.openrouter import GrievancePolicy

    async def exercise():
        conn = await psycopg.AsyncConnection.connect(
            host="127.0.0.1",
            port=55435,
            dbname="grp_dev",
            user="grp_app",
            password=os.environ["GRP_STAGE2_TEST_PASSWORD"],
            row_factory=dict_row,
        )

        class Pool:
            @asynccontextmanager
            async def connection(self):
                yield conn

        class Storage:
            def read(self, key):
                return b"new fictional recording bytes"

        class Guard:
            def __init__(self):
                self.lock = asyncio.Lock()
                self.conn = conn

        class Budget:
            async def consume(self):
                pass

        try:
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,is_active)
                   SELECT user_type_id,'Consent audio test',true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id"""
            )
            user_id = (await cur.fetchone())["user_id"]
            audio = StoredFile(
                "audio/" + uuid4().hex + ".webm", "test.webm", "audio/webm", 29, "AUDIO"
            )
            ticket = await register_submission(
                conn,
                user_id=user_id,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(uuid4().bytes).digest(),
                description=None,
                language="en",
                source_channel="WEB",
                input_mode="VOICE",
                audio=audio,
                evidence=None,
                external_ai_consent=True,
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (ticket.ticket_id,)
            )
            run_id = (await cur.fetchone())["run_id"]
            token = uuid4()
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                   lease_until=clock_timestamp()+interval '2 minutes' WHERE run_id=%s""",
                (token, run_id),
            )
            scope = ToolContext(run_id, ticket.ticket_id, "test", token)
            policy = GrievancePolicy(bytes([11]) * 32)
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(
                        200, json={"text": "A fictional lamp is broken", "model": "stt"}
                    )
                )
            ) as client:
                provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
                executor = SupervisorExecutor(
                    Pool(), policy, type("Registry", (), {"provider": provider})(), None, Storage()
                )
                context = await executor._context(scope, Budget(), Guard())
                assert context.transcript == "A fictional lamp is broken"
                policy.verify_transcript(context)
                recovered = await executor._context(scope, Budget(), Guard())
                assert recovered.transcript == context.transcript
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
