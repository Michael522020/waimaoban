"""签发与校验 JWT。密钥只放在 secrets/jwt.key。"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

import jwt

from waimaoban.config import Settings, write_secret
from waimaoban.db import UserRecord
from waimaoban.errors import AuthError, ConfigError

TOKEN_TTL_SECONDS = 24 * 60 * 60
_ALGORITHM = "HS256"
_SECRET_NAME = "jwt.key"


def ensure_jwt_secret(settings: Settings) -> str:
    path = settings.secrets_dir / _SECRET_NAME
    if path.is_file():
        secret = path.read_text(encoding="utf-8").strip()
        if not secret:
            raise ConfigError("登录密钥无效，请检查 secrets/jwt.key")
        return secret
    secret = secrets.token_urlsafe(32)
    write_secret(settings, _SECRET_NAME, secret)
    return secret


def encode_token(user: UserRecord, secret: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(seconds=TOKEN_TTL_SECONDS),
    }
    encoded = jwt.encode(payload, secret, algorithm=_ALGORITHM)
    if isinstance(encoded, bytes):
        return encoded.decode("utf-8")
    return encoded


def decode_user_id(token: str, secret: str) -> str:
    try:
        payload = jwt.decode(token, secret, algorithms=[_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("登录已过期，请重新登录") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("登录凭证无效，请重新登录") from exc
    if not isinstance(payload, dict):
        raise AuthError("登录凭证无效，请重新登录")
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        raise AuthError("登录凭证无效，请重新登录")
    return subject
