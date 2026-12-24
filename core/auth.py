"""
Authentication, Password Hashing, Signed Session Tokens, & Tenant Access Guardrails.

Zero-native-dependency stdlib crypto:
- PBKDF2-HMAC-SHA256 (260,000 iterations + random 16-byte salt)
- HMAC-SHA256 signed JWT tokens stored in HttpOnly cookie (`verified_session`) or Bearer header
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import HTTPException, Request, Response

from core.storage import DEFAULT_DATA_DIR, PersistentStore

AUTH_COOKIE_NAME = "verified_session"
TOKEN_TTL_SECONDS = int(os.environ.get("SYNTRA_TOKEN_TTL_SECONDS", str(7 * 86400)))


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(val: str) -> bytes:
    pad = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + pad)


def _get_signing_secret(data_dir: Path = DEFAULT_DATA_DIR) -> bytes:
    env_secret = os.environ.get("SYNTRA_AUTH_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")

    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / ".auth_secret"
    if secret_file.exists():
        text = secret_file.read_text(encoding="utf-8").strip()
        if text:
            return text.encode("utf-8")

    generated = secrets.token_urlsafe(48)
    secret_file.write_text(generated, encoding="utf-8")
    return generated.encode("utf-8")


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 260_000)
    return f"pbkdf2_sha256$260000${_b64url_encode(salt)}${_b64url_encode(dk)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(dk_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_access_token(user_id: str, email: str, data_dir: Path = DEFAULT_DATA_DIR) -> str:
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    now = int(time.time())
    payload = _b64url_encode(
        json.dumps(
            {"sub": user_id, "email": email, "iat": now, "exp": now + TOKEN_TTL_SECONDS},
            separators=(",", ":"),
        ).encode("utf-8")
    )
    msg = f"{header}.{payload}".encode("ascii")
    sig = _b64url_encode(hmac.new(_get_signing_secret(data_dir), msg, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def decode_access_token(token: str, data_dir: Path = DEFAULT_DATA_DIR) -> Optional[Dict[str, Any]]:
    try:
        parts = token.strip().split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        msg = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = _b64url_encode(hmac.new(_get_signing_secret(data_dir), msg, hashlib.sha256).digest())
        if not hmac.compare_digest(sig_b64, expected_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def set_auth_cookie(response: Response, token: str) -> None:
    is_prod = os.environ.get("SYNTRA_ENV", "").lower() == "production"
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=TOKEN_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")


def get_current_user_optional(request: Request, store: PersistentStore) -> Optional[Dict[str, Any]]:
    token: Optional[str] = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = request.cookies.get(AUTH_COOKIE_NAME)
    if not token:
        return None

    claims = decode_access_token(token, data_dir=store.data_dir)
    if not claims or not claims.get("sub"):
        return None
    return store.get_user_by_id(str(claims["sub"]))


def require_authenticated_user(request: Request, store: PersistentStore) -> Dict[str, Any]:
    user = get_current_user_optional(request, store)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def enforce_workspace_access(
    store: PersistentStore,
    session_id: str,
    user: Optional[Dict[str, Any]],
) -> None:
    """
    Enforces strict tenant ownership:
    - If a workspace is owned by a user, ONLY that authenticated owner may access/modify/delete it.
    - If `SYNTRA_REQUIRE_AUTH=true`, all workspace access requires an authenticated user.
    """
    require_auth = os.environ.get("SYNTRA_REQUIRE_AUTH", "").strip().lower() in ("1", "true", "yes")
    if require_auth and user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")

    meta = store.get_workspace_meta(session_id)
    if not meta:
        return

    owner_id = meta.get("owner_user_id")
    if owner_id is not None:
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in required to access this workspace.")
        if user.get("id") != owner_id:
            raise HTTPException(status_code=403, detail="You do not have permission to access this workspace.")
