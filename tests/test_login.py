import asyncio

import httpx
import pytest

from grp_app.auth.login import InvalidLogin, normalize_contact
from grp_app.providers.msg91 import AsyncMsg91, Msg91Error


@pytest.mark.parametrize("contact", ["", "  "])
def test_empty_contact_is_rejected_before_provider_use(contact):
    with pytest.raises(InvalidLogin):
        normalize_contact(contact)




def test_msg91_checks_business_status_and_verified_identifier():
    async def exercise():
        calls = []

        def handler(request):
            calls.append(request.url.path)
            if request.url.path.endswith("sendOtp"):
                return httpx.Response(200, json={"type": "success", "message": "reference"})
            if request.url.path.endswith("verifyOtp"):
                return httpx.Response(200, json={"type": "success", "message": "temporary-token"})
            return httpx.Response(200, json={"type": "success", "message": "10000000000"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncMsg91(client, "synthetic-key", "synthetic-widget")
            assert await provider.send("+10000000000") == "reference"
            await provider.verify("reference", "123456", "+10000000000")
            with pytest.raises(Msg91Error):
                await provider.verify("reference", "123456", "+10000000001")
        assert calls[:3] == [
            "/api/v5/widget/sendOtp",
            "/api/v5/widget/verifyOtp",
            "/api/v5/widget/verifyAccessToken",
        ]

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"type": "error", "message": "private provider detail"}
                )
            )
        ) as client:
            with pytest.raises(Msg91Error) as error:
                await AsyncMsg91(client, "synthetic-key", "synthetic-widget").send("+10000000000")
            assert "private provider detail" not in str(error.value)

    asyncio.run(exercise())






