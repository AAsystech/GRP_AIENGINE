import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from grp_app.db.repositories.ai_runs import ClaimedRun
from grp_app.providers.openrouter import ProviderFailure, ProviderTransient
from grp_app.tools.registry import ToolContext
from grp_app.workers.runtime import IntegratedWorker


def test_worker_cannot_claim_without_executor_and_authorized_selector(monkeypatch):
    async def exercise():
        claim = AsyncMock(side_effect=AssertionError("must not claim"))
        monkeypatch.setattr("grp_app.workers.runtime.ai_runs.claim", claim)
        worker = IntegratedWorker(None, None, executor=AsyncMock(), candidate_selector=None)
        worker.start()
        await asyncio.sleep(0)
        assert not worker.healthy
        await worker.stop()
        claim.assert_not_awaited()
        selector = AsyncMock(return_value=uuid4())
        worker = IntegratedWorker(None, None, executor=None, candidate_selector=selector)
        worker.start()
        await asyncio.sleep(0)
        assert not worker.healthy
        await worker.stop()
        selector.assert_not_awaited()

    asyncio.run(exercise())


def test_executor_return_alone_cannot_complete_a_run(monkeypatch):
    async def exercise():
        class Checkpoints:
            @asynccontextmanager
            async def open(self, scope):
                yield object()

        finish = AsyncMock(return_value=True)
        monkeypatch.setattr(
            "grp_app.workers.runtime.ai_runs.is_completed", AsyncMock(return_value=False)
        )
        monkeypatch.setattr("grp_app.workers.runtime.ai_runs.finish", finish)
        executor = AsyncMock(return_value="completed")
        worker = IntegratedWorker(None, Checkpoints(), executor=executor)
        run = ClaimedRun(ToolContext(uuid4(), 1, "test", uuid4()), 1)
        await worker._execute(run)
        finish.assert_awaited_once_with(None, run, outcome="failed")

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "failure,outcome",
    [(ProviderTransient("temporary"), "retry"), (ProviderFailure("permanent"), "failed")],
)
def test_worker_distinguishes_retryable_and_terminal_provider_failures(
    monkeypatch, failure, outcome
):
    async def exercise():
        class Checkpoints:
            @asynccontextmanager
            async def open(self, scope):
                yield object()

        finish = AsyncMock(return_value=True)
        monkeypatch.setattr("grp_app.workers.runtime.ai_runs.finish", finish)
        worker = IntegratedWorker(None, Checkpoints(), executor=AsyncMock(side_effect=failure))
        run = ClaimedRun(ToolContext(uuid4(), 1, "test", uuid4()), 1)
        await worker._execute(run)
        finish.assert_awaited_once_with(None, run, outcome=outcome)

    asyncio.run(exercise())
