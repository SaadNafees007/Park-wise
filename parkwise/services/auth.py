"""Authentication, password hashing, and RBAC token verification (standard-library crypto)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from typing import Optional

_SECRET_KEY = os.environ.get("PARKWISE_SECRET", "parkwise-csc301-comsats-daa-secret-key").encode("utf-8")
_TOKEN_TTL_SECONDS = 60 * 60 * 24  # 24 hours


@dataclass(slots=True)
class AuthUser:
    user_id: str
    email: str
    full_name: str
    role: str  # DRIVER | ADMIN


def hash_password(password: str) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 and a 16-byte random salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, digest_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return hmac.compare_digest(candidate, expected)


def create_access_token(user: AuthUser, ttl_seconds: int = _TOKEN_TTL_SECONDS) -> str:
    payload = {
        "sub": user.user_id,
        "email": user.email,
        "name": user.full_name,
        "role": user.role,
        "exp": int(time.time()) + ttl_seconds,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_SECRET_KEY, b64_payload.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{b64_payload}.{b64_sig}"


def decode_access_token(token: str) -> Optional[AuthUser]:
    try:
        b64_payload, b64_sig = token.split(".", 1)
    except ValueError:
        return None
    expected_sig = hmac.new(_SECRET_KEY, b64_payload.encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
    if not hmac.compare_digest(b64_sig, expected_b64):
        return None
    padded = b64_payload + "=" * (-len(b64_payload) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except Exception:
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return AuthUser(
        user_id=payload["sub"],
        email=payload["email"],
        full_name=payload["name"],
        role=payload["role"],
    )
