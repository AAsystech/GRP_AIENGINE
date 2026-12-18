"""Explicit single-recipient MSG91 check; inputs are read without terminal echo."""

import asyncio
import getpass

import httpx

from grp_app.auth.login import normalize_contact
from grp_app.config import AppConfig
from grp_app.providers.msg91 import AsyncMsg91, Msg91Error


async def main():
    try:
        config = AppConfig()
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            provider = AsyncMsg91(
                client, config.msg91_auth_key.get_secret_value(), config.msg91_widget_id
            )
            if not provider.configured:
                print("MSG91 live check: credentials unavailable", flush=True)
                return 1
            contact = normalize_contact(getpass.getpass("Private recipient: "))
            reference = await provider.send(contact)
            print("MSG91 live check: provider accepted the OTP request", flush=True)
            code = getpass.getpass("Private one-time code: ")
            if not code.isascii() or not code.isdigit() or not 4 <= len(code) <= 9:
                print("MSG91 live check: invalid code format", flush=True)
                return 1
            await provider.verify(reference, code, contact)
            print("MSG91 live check: OTP and contact verification succeeded", flush=True)
            return 0
    except (Msg91Error, ValueError):
        print("MSG91 live check: provider rejected or could not verify the request", flush=True)
    except Exception:
        print("MSG91 live check: local execution unavailable", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
