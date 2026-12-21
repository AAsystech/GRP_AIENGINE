import asyncio

from fastapi.testclient import TestClient

from grp_app.api.body_limit import BodyLimitMiddleware
from grp_app.main import app


def test_chunked_body_is_rejected_before_application():
    async def exercise():
        sent = []
        called = False
        messages = iter(
            [
                {"type": "http.request", "body": b"123", "more_body": True},
                {"type": "http.request", "body": b"456", "more_body": False},
            ]
        )

        async def app(scope, receive, send):
            nonlocal called
            called = True

        async def receive():
            return next(messages)

        async def send(message):
            sent.append(message)

        await BodyLimitMiddleware(app, max_bytes=5)(
            {"type": "http", "method": "POST"}, receive, send
        )
        assert not called
        assert sent[0]["status"] == 413

    asyncio.run(exercise())


def test_invalid_host_cannot_bypass_sensitive_validation_redaction():
    secret = "synthetic-private-input"
    client = TestClient(app)
    response = client.post(
        "/api/v1/identity/registration/challenges",
        headers={"host": "localhost/attacker"},
        json={"mobile": secret},
    )
    assert response.status_code == 422
    assert secret not in response.text
    assert response.json()["detail"] == "Invalid request"
