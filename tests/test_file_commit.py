"""Verify conservative file handling around a transaction outcome."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request, Response

from grp_app.api.schemas import GrievanceSubmitRequest
import grp_app.services.grievances as grievances
from grp_app.storage.local import LocalStorage


@pytest.mark.parametrize("commit_error, expected_file", [(False, False), (True, True)])
def test_uncommitted_file_cleanup_and_ambiguous_commit_retention(
    tmp_path, monkeypatch, commit_error, expected_file
):
    storage = LocalStorage(tmp_path / "private")
    stored = storage.save(b"test audio", kind="audio", extension="wav", content_type="audio/wav")

    class Transaction:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            if commit_error and exc_type is None:
                raise RuntimeError("simulated uncertain commit")

    class Connection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        def transaction(self):
            return Transaction()

    class Pool:
        def connection(self):
            return Connection()

    state = SimpleNamespace(
        db_pool=Pool(),
        file_storage=storage,
        audio_validation=asyncio.Semaphore(1),
        config=SimpleNamespace(cors_allowed_origins=""),
    )
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [],
            "app": SimpleNamespace(state=state),
        }
    )
    payload = GrievanceSubmitRequest(
        idempotency_key=uuid4(),
        input_mode="VOICE",
        audio_base64="YWJjZGVm",
        audio_format="wav",
        language="en",
        source_channel="WEB",
    )
    monkeypatch.setattr(grievances, "save_audio", lambda *args: stored)
    monkeypatch.setattr(grievances, "current_citizen", AsyncMock(return_value={"user_id": 1}))
    register = AsyncMock(
        return_value=SimpleNamespace(created=True, ticket_id=1, ticket_number="test")
    )
    if not commit_error:
        register.side_effect = RuntimeError("simulated insert failure")
    monkeypatch.setattr(grievances, "register_submission", register)
    with pytest.raises(HTTPException) as error:
        asyncio.run(grievances.submit_grievance(payload, request, Response()))
    assert error.value.status_code == 503
    assert (storage.root / stored.key).exists() is expected_file
