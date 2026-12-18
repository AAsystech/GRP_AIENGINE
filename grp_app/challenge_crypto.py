"""Authenticated encryption for provider request IDs bound to a GRP challenge."""

from __future__ import annotations

import os
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class ChallengeProtectionError(ValueError):
    pass


def _aad(challenge_id: uuid.UUID, purpose: str) -> bytes:
    if purpose not in {
        "REGISTER",
        "LOGIN",
        "LINK",
        "CHANGE",
        "STEP_UP",
        "STAFF_VERIFY",
        "CITIZEN_VERIFY",
    }:
        raise ChallengeProtectionError("Invalid challenge purpose")
    return b"grp-provider-request-v1\0" + challenge_id.bytes + b"\0" + purpose.encode("ascii")


def encrypt_request_id(key: bytes, challenge_id: uuid.UUID, purpose: str, request_id: str) -> bytes:
    if len(key) != 32 or not request_id or len(request_id.encode("utf-8")) > 4096:
        raise ChallengeProtectionError("Invalid challenge protection input")
    nonce = os.urandom(12)
    return (
        b"\x01"
        + nonce
        + AESGCM(key).encrypt(nonce, request_id.encode("utf-8"), _aad(challenge_id, purpose))
    )


def decrypt_request_id(key: bytes, challenge_id: uuid.UUID, purpose: str, protected: bytes) -> str:
    if len(key) != 32 or len(protected) < 30 or len(protected) > 4125 or protected[0] != 1:
        raise ChallengeProtectionError("Invalid protected challenge")
    try:
        result = AESGCM(key).decrypt(protected[1:13], protected[13:], _aad(challenge_id, purpose))
        return result.decode("utf-8")
    except (InvalidTag, UnicodeDecodeError):
        raise ChallengeProtectionError("Invalid protected challenge") from None
