import uuid

import pytest

from grp_app.challenge_crypto import (
    ChallengeProtectionError,
    decrypt_request_id,
    encrypt_request_id,
)


def test_request_id_encryption_binds_challenge_and_purpose():
    key = bytes(range(32))
    challenge = uuid.uuid4()
    first = encrypt_request_id(key, challenge, "LOGIN", "synthetic-provider-request")
    second = encrypt_request_id(key, challenge, "LOGIN", "synthetic-provider-request")
    assert first != second
    assert b"synthetic-provider-request" not in first
    assert decrypt_request_id(key, challenge, "LOGIN", first) == "synthetic-provider-request"
    for wrong_id, wrong_purpose in [(uuid.uuid4(), "LOGIN"), (challenge, "REGISTER")]:
        with pytest.raises(ChallengeProtectionError):
            decrypt_request_id(key, wrong_id, wrong_purpose, first)
    with pytest.raises(ChallengeProtectionError):
        decrypt_request_id(key, challenge, "LOGIN", first[:-1] + bytes([first[-1] ^ 1]))


def test_provisioned_citizen_verification_request_id_is_protected():
    key = bytes(range(32))
    challenge = uuid.uuid4()
    cipher = encrypt_request_id(key, challenge, "CITIZEN_VERIFY", "synthetic-request")
    assert decrypt_request_id(key, challenge, "CITIZEN_VERIFY", cipher) == "synthetic-request"
