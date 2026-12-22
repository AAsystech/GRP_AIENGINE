import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from grp_app.providers.msg91 import (
    AsyncMsg91,
    Msg91Error,
    Msg91HttpError,
    Msg91Rejected,
    Msg91Uncertain,
)
from grp_app.providers.otp import (
    OTPHttpError,
    OTPProvider,
    OTPProviderError,
    OTPRejected,
    OTPUncertain,
)
from grp_app.auth.login import log_send_failure


def test_async_msg91_implements_common_provider_contract():
    class Client:
        pass

    provider = AsyncMsg91(Client(), "key", "widget")
    assert isinstance(provider, OTPProvider)


def test_widget_send_retry_verify_and_contact_binding():
    async def exercise():
        calls = []

        def handler(request):
            calls.append((request.url.path, dict(request.headers), json.loads(request.content)))
            values = {
                "sendOtp": "request-reference",
                "retryOtp": "retry-reference",
                "verifyOtp": "access-token",
                "verifyAccessToken": "10000000000",
            }
            return httpx.Response(
                200,
                json={"type": "success", "message": values[request.url.path.rsplit("/", 1)[-1]]},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncMsg91(client, "synthetic-key", "synthetic-widget")
            assert await provider.send("+10000000000") == "request-reference"
            assert await provider.retry("request-reference", "11") == "retry-reference"
            await provider.verify("request-reference", "123456", "+10000000000")
            with pytest.raises(Msg91Error):
                await provider.verify("request-reference", "123456", "+10000000001")
        assert [call[0].rsplit("/", 1)[-1] for call in calls[:4]] == [
            "sendOtp",
            "retryOtp",
            "verifyOtp",
            "verifyAccessToken",
        ]
        assert calls[0][1]["authkey"] == "synthetic-key"
        assert calls[0][2] == {"widgetId": "synthetic-widget", "identifier": "10000000000"}
        assert calls[1][2]["widgetId"] == "synthetic-widget"
        assert calls[1][2]["reqId"] == "request-reference"
        assert calls[1][2]["retryChannel"] == "11"
        assert calls[2][2] == {
            "widgetId": "synthetic-widget",
            "reqId": "request-reference",
            "otp": "123456",
        }
        assert calls[3][2] == {"access-token": "access-token"}

    asyncio.run(exercise())


def test_provider_rejection_exposes_only_fixed_category():
    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    json={
                        "type": "error",
                        "message": "Invalid Widget ID secret@example.invalid +12025550123 123456",
                    },
                )
            )
        ) as client:
            provider = AsyncMsg91(client, "synthetic-key", "widget")
            with pytest.raises(Msg91Rejected) as failure:
                await provider.send("+10000000000")
            assert isinstance(failure.value, OTPRejected)
            assert isinstance(failure.value, OTPProviderError)
            assert failure.value.category == "widget_id_invalid"
            assert set(failure.value.markers) <= {"widget", "invalid"}
            assert all(
                value not in str(failure.value)
                and value not in failure.value.category
                and value not in repr(failure.value.markers)
                for value in ("secret@example.invalid", "+12025550123", "123456")
            )

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("status", "category"), [(401, "authentication"), (429, "rate_limit"), (503, "unavailable")]
)
def test_http_error_exposes_only_status_and_fixed_category(status, category):
    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(status, text="private-contact private-token")
            )
        ) as client:
            with pytest.raises(Msg91HttpError) as failure:
                await AsyncMsg91(client, "key", "widget").send("+10000000000")
            assert isinstance(failure.value, OTPHttpError)
            assert isinstance(failure.value, OTPProviderError)
            assert failure.value.http_status == status
            assert failure.value.category == category
            assert "private" not in str(failure.value)
            assert "private" not in repr(vars(failure.value))

    asyncio.run(exercise())


def test_http_status_diagnostic_is_sanitized(caplog):
    challenge_id = uuid4()
    log_send_failure(challenge_id, Msg91HttpError(401))
    assert "category=authentication provider_status=401" in caplog.text
    assert f"correlation_id={challenge_id}" in caplog.text


def test_http_json_rejection_never_retains_response_data():
    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    401, json={"type": "error", "message": "invalid authkey private-contact"}
                )
            )
        ) as client:
            with pytest.raises(Msg91HttpError) as failure:
                await AsyncMsg91(client, "key", "widget").send("+10000000000")
            assert failure.value.http_status == 401
            assert failure.value.category == "authentication"
            assert "private-contact" not in str(failure.value)
            assert "private-contact" not in repr(vars(failure.value))

    asyncio.run(exercise())


def test_provider_errors_and_timeout_do_not_expose_response_or_inputs():
    async def exercise():
        for mode in ("business", "http", "timeout"):

            def handler(request):
                if mode == "timeout":
                    raise httpx.ReadTimeout("private token and contact", request=request)
                if mode == "http":
                    return httpx.Response(401, text="private token and contact")
                return httpx.Response(
                    200, json={"type": "error", "message": "private token and contact"}
                )

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(Msg91Error) as error:
                    await AsyncMsg91(client, "key", "widget").send("+10000000000")
                assert "private" not in str(error.value) and "10000000000" not in str(error.value)
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: pytest.fail("network not allowed"))
        ) as client:
            provider = AsyncMsg91(client, "", "widget")
            assert not provider.configured
            with pytest.raises(Msg91Error):
                await provider.send("+10000000000")

    asyncio.run(exercise())


def test_access_token_timeout_and_oversized_response_fail_closed_without_secrets():
    async def exercise():
        for scenario in ("access_token_timeout", "oversized"):
            operations = []

            def handler(request):
                operation = request.url.path.rsplit("/", 1)[-1]
                operations.append(operation)
                if scenario == "oversized":
                    return httpx.Response(200, content=b"x" * 16_385)
                if operation == "verifyOtp":
                    return httpx.Response(200, json={"type": "success", "message": "private-token"})
                raise httpx.ReadTimeout("private-token private-contact", request=request)

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                provider = AsyncMsg91(client, "private-key", "widget")
                with pytest.raises(Msg91Uncertain) as error:
                    await provider.verify("private-reference", "123456", "+10000000000")
                diagnostic = str(error.value)
                for secret in ("private-token", "private-contact", "private-reference", "123456"):
                    assert secret not in diagnostic
                if scenario == "access_token_timeout":
                    assert operations == ["verifyOtp", "verifyAccessToken"]
                else:
                    assert operations == ["verifyOtp"]

    asyncio.run(exercise())


def test_explicit_otp_rejection_differs_from_indeterminate_verification():
    async def exercise():
        for scenario in ("rejected", "verify_timeout", "token_timeout"):

            def handler(request):
                operation = request.url.path.rsplit("/", 1)[-1]
                if scenario == "rejected":
                    return httpx.Response(200, json={"type": "error", "message": "private"})
                if scenario == "verify_timeout" or operation == "verifyAccessToken":
                    raise httpx.ReadTimeout("private", request=request)
                return httpx.Response(200, json={"type": "success", "message": "private-token"})

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                provider = AsyncMsg91(client, "private-key", "widget")
                error_type = Msg91Rejected if scenario == "rejected" else Msg91Uncertain
                with pytest.raises(error_type) as failure:
                    await provider.verify("private-reference", "123456", "+10000000000")
                assert isinstance(failure.value, OTPRejected if scenario == "rejected" else OTPUncertain)
                assert "private" not in str(failure.value)

    asyncio.run(exercise())
