"""密码强度与哈希。新密码使用 bcrypt；旧的 scrypt 记录仍可校验。"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

import bcrypt

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_BCRYPT_ROUNDS = 12
_MAX_BYTES = 72


def validate_username(username: str) -> str:
    """返回去掉首尾空白后的用户名；不合法时抛出 ValueError（中文）。"""
    name = username.strip()
    if not name:
        raise ValueError("用户名不能为空")
    if len(name) > 64:
        raise ValueError("用户名不能超过 64 个字符")
    if any(char.isspace() for char in name):
        raise ValueError("用户名不能包含空白字符")
    return name


def validate_password(password: str) -> None:
    """密码至少 8 位，且同时包含字母和数字。"""
    if len(password.encode("utf-8")) > _MAX_BYTES:
        raise ValueError("密码不能超过 72 个字节")
    if (
        len(password) < 8
        or re.search(r"[A-Za-z]", password) is None
        or re.search(r"\d", password) is None
    ):
        raise ValueError("密码至少 8 位，且必须同时包含字母和数字")


def hash_password(password: str) -> str:
    validate_password(password)
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=_BCRYPT_ROUNDS))
    return hashed.decode("utf-8")


def verify_password(password: str, stored: str) -> bool:
    """校验密码。格式不符时返回 False，不抛出明文相关细节。"""
    try:
        if stored.startswith("$2"):
            return bcrypt.checkpw(password.encode("utf-8"), stored.encode("utf-8"))
        if stored.startswith("scrypt$"):
            return _verify_scrypt(password, stored)
    except (ValueError, TypeError):
        return False
    return False


def _verify_scrypt(password: str, stored: str) -> bool:
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    n = int(parts[1])
    r = int(parts[2])
    p = int(parts[3])
    salt = bytes.fromhex(parts[4])
    expected = bytes.fromhex(parts[5])
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected) or _SCRYPT_DKLEN,
    )
    return hmac.compare_digest(derived, expected)


_DUMMY: str | None = None


def dummy_hash() -> str:
    """用户不存在时也走一次校验，避免用耗时差异判断用户名。"""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(secrets.token_urlsafe(16) + "a1")
    return _DUMMY
