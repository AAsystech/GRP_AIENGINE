"""Lifespan releases acquired resources even if startup or shutdown fails."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI

import grp_app.main as main


def test_startup_failure_closes_http_client_and_pool(monkeypatch):
    pool = Mock(open=AsyncMock(), close=AsyncMock())
    client = Mock(aclose=AsyncMock())
    monkeypatch.setattr(main, "create_pool", lambda _: pool)
    monkeypatch.setattr(main.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(main, "LocalStorage", Mock(side_effect=RuntimeError("storage failure")))

    async def exercise():
        with pytest.raises(RuntimeError, match="storage failure"):
            async with main.lifespan(FastAPI()):
                pytest.fail("startup must fail")

    asyncio.run(exercise())
    client.aclose.assert_awaited_once()
    pool.close.assert_awaited_once()


def test_worker_stop_failure_still_closes_http_client_and_pool(monkeypatch):
    pool = Mock(open=AsyncMock(), close=AsyncMock())
    client = Mock(aclose=AsyncMock())
    worker = Mock(start=Mock(), stop=AsyncMock(side_effect=RuntimeError("stop failure")))
    monkeypatch.setattr(main, "create_pool", lambda _: pool)
    monkeypatch.setattr(main.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(main, "IntegratedWorker", lambda *args, **kwargs: worker)

    async def exercise():
        with pytest.raises(RuntimeError, match="stop failure"):
            async with main.lifespan(FastAPI()):
                pass

    asyncio.run(exercise())
    worker.stop.assert_awaited_once()
    client.aclose.assert_awaited_once()
    pool.close.assert_awaited_once()
