from datetime import timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_argon2id_password_hashing_and_verification() -> None:
    h1 = hash_password("StrongPass123!")
    h2 = hash_password("StrongPass123!")
    assert h1.startswith("$argon2id$")
    assert h1 != h2
    assert verify_password("StrongPass123!", h1) is True
    assert verify_password("WrongPass123!", h1) is False


def test_jwt_create_and_decode_roundtrip() -> None:
    uid = uuid4()
    token, expires_in = create_access_token(
        user_id=uid,
        role="researcher",
        expires_delta=timedelta(minutes=15),
    )
    assert expires_in == 900
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["role"] == "researcher"
    assert payload["exp"] > payload["iat"]


def test_jwt_rejects_expired_and_tampered_tokens() -> None:
    uid = uuid4()
    expired_token, _ = create_access_token(
        user_id=uid,
        role="operator",
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired_token)

    valid_token, _ = create_access_token(user_id=uid, role="operator")
    tampered = valid_token[:-4] + ("AAAA" if not valid_token.endswith("AAAA") else "BBBB")
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(tampered)
