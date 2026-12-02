"""密码哈希与 JWT 校验。"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from waimaoban.api.jwt_tokens import decode_user_id, encode_token
from waimaoban.db import UserRecord
from waimaoban.errors import AuthError
from waimaoban.passwords import hash_password, verify_password


def test_bcrypt_roundtrip_and_legacy_scrypt() -> None:
    stored = hash_password("Admin1234")
    assert stored.startswith("$2")
    assert "Admin1234" not in stored
    assert verify_password("Admin1234", stored)
    assert not verify_password("Admin1235", stored)

    salt = bytes.fromhex("11" * 16)
    derived = hashlib.scrypt(b"Admin1234", salt=salt, n=2**14, r=8, p=1, dklen=32)
    legacy = f"scrypt${2**14}$8$1${salt.hex()}${derived.hex()}"
    assert verify_password("Admin1234", legacy)
    assert not verify_password("nope1234", legacy)
    assert not verify_password("Admin1234", "not-a-hash")


def test_password_limits() -> None:
    with pytest.raises(ValueError, match="密码至少 8 位"):
        hash_password("short")
    with pytest.raises(ValueError, match="72 个字节"):
        hash_password("密" * 30 + "a1")


def test_token_roundtrip_and_rejection() -> None:
    user = UserRecord(id="user-1", username="admin", role="admin", created_at="now")
    secret = "unit-test-secret-0123456789abcdef"
    token = encode_token(user, secret)
    assert decode_user_id(token, secret) == "user-1"
    with pytest.raises(AuthError, match="登录凭证无效"):
        decode_user_id(token, "other-secret-0123456789abcdef-extra")

    expired = jwt.encode(
        {"sub": "user-1", "exp": datetime.now(UTC) - timedelta(seconds=5)},
        secret,
        algorithm="HS256",
    )
    with pytest.raises(AuthError, match="登录已过期"):
        decode_user_id(expired, secret)

    none_token = _unsigned({"alg": "none", "typ": "JWT"}, {"sub": "user-1"})
    with pytest.raises(AuthError, match="登录凭证无效"):
        decode_user_id(none_token, secret)


def _unsigned(header: dict[str, str], payload: dict[str, str]) -> str:
    def part(value: dict[str, str]) -> str:
        raw = json.dumps(value, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    return f"{part(header)}.{part(payload)}."
