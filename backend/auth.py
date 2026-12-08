"""Session-based authentication, password hashing, and Google Sign-In verification."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Any, Optional

import httpx
from fastapi import HTTPException, Request, Response

from backend.database import get_connection, now_iso

SESSION_COOKIE_NAME = "smart_inv_session"
SESSION_DAYS = 90
_PBKDF2_ITERS = 200_000


def get_google_client_id() -> str:
    return os.environ.get("GOOGLE_CLIENT_ID", "").strip()


def validate_username(username: str) -> str:
    cleaned = (username or "").strip().lower()
    if len(cleaned) < 2 or len(cleaned) > 120:
        raise ValueError("帳號或信箱長度須介於 2 到 120 個字元之間。")
    if re.search(r"[\s\x00-\x1f\x7f]", cleaned):
        raise ValueError("帳號不可包含空白或控制字元。")
    return cleaned


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), _PBKDF2_ITERS)
    return f"pbkdf2_sha256${_PBKDF2_ITERS}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iter_str, salt, expected_hex = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iter_str)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), iters)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def _format_user_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "email": row["email"],
        "avatar_url": row["avatar_url"],
        "auth_provider": row["auth_provider"] or "local",
        "expiry_warn_days": row["expiry_warn_days"],
        "expiry_urgent_days": row["expiry_urgent_days"],
    }


def create_session(conn: Any, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    expires_at = (now + timedelta(days=SESSION_DAYS)).isoformat()
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, expires_at, now.isoformat()),
    )
    return token


def delete_session(conn: Any, token: str) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def get_user_by_token(conn: Any, token: str) -> Optional[dict[str, Any]]:
    if not token:
        return None
    row = conn.execute(
        """
        SELECT u.id, u.username, u.display_name, u.email, u.avatar_url, u.auth_provider,
               u.expiry_warn_days, u.expiry_urgent_days, s.expires_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token = ?
        """,
        (token,),
    ).fetchone()
    if not row:
        return None
    try:
        if datetime.fromisoformat(row["expires_at"]) < datetime.now():
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return None
    except ValueError:
        return None
    return _format_user_dict(row)


def extract_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    return None


def get_optional_user(request: Request) -> Optional[dict[str, Any]]:
    token = extract_token(request)
    if not token:
        return None
    with get_connection() as conn:
        return get_user_by_token(conn, token)


def get_current_user(request: Request) -> dict[str, Any]:
    user = get_optional_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="請先登入帳號。")
    return user


def set_session_cookie(response: Response, token: str, remember_me: bool = True) -> None:
    secure_cookie = os.environ.get("COOKIE_SECURE", "").strip().lower() == "true"
    cookie_kwargs: dict[str, Any] = {
        "key": SESSION_COOKIE_NAME,
        "value": token,
        "httponly": True,
        "samesite": "lax",
        "secure": secure_cookie,
        "path": "/",
    }
    if remember_me:
        cookie_kwargs["max_age"] = SESSION_DAYS * 86400
    response.set_cookie(**cookie_kwargs)


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def register_user(
    conn: Any,
    username: str,
    password: str,
    display_name: Optional[str] = None,
) -> tuple[dict[str, Any], str]:
    clean_username = validate_username(username)
    if len(password or "") < 6:
        raise ValueError("密碼長度至少需 6 個字元。")

    email = clean_username if "@" in clean_username else None
    existing = conn.execute(
        "SELECT id FROM users WHERE username = ? OR (email IS NOT NULL AND email = ?)",
        (clean_username, clean_username),
    ).fetchone()
    if existing:
        raise ValueError("此 Gmail 或帳號名稱已被註冊，請直接登入。")

    default_name = clean_username.split("@")[0] if email else clean_username
    clean_display = (display_name or "").strip()[:40] or default_name
    pw_hash = hash_password(password)
    cur = conn.execute(
        """
        INSERT INTO users (
            username, email, google_sub, avatar_url, auth_provider,
            display_name, password_hash, expiry_warn_days, expiry_urgent_days, created_at
        )
        VALUES (?, ?, NULL, NULL, 'local', ?, ?, 7, 3, ?)
        """,
        (clean_username, email, clean_display, pw_hash, now_iso()),
    )
    user_id = cur.lastrowid
    token = create_session(conn, user_id)
    user = {
        "id": user_id,
        "username": clean_username,
        "display_name": clean_display,
        "email": email,
        "avatar_url": None,
        "auth_provider": "local",
        "expiry_warn_days": 7,
        "expiry_urgent_days": 3,
    }
    return user, token


async def verify_google_id_token(credential: str, expected_client_id: str) -> dict[str, Any]:
    """Validate a Google Identity Services ID token via Google's tokeninfo endpoint."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": credential},
            )
    except httpx.RequestError as exc:
        raise ValueError("無法連線到 Google 驗證服務，請稍後再試。") from exc

    if resp.status_code != 200:
        raise ValueError("Google 登入憑證無效或已過期，請重新登入。")

    data = resp.json()
    if data.get("aud") != expected_client_id:
        raise ValueError("Google 登入應用程式設定不符。")
    if data.get("iss") not in ("https://accounts.google.com", "accounts.google.com"):
        raise ValueError("Google 憑證簽發者無效。")
    if str(data.get("email_verified", "")).lower() != "true":
        raise ValueError("此 Google 帳號信箱尚未完成驗證。")

    email = str(data.get("email") or "").strip().lower()
    sub = str(data.get("sub") or "").strip()
    if not email or not sub:
        raise ValueError("無法取得 Google 帳號信箱資訊。")

    display_name = str(data.get("name") or email.split("@")[0]).strip()[:40]
    picture = str(data.get("picture") or "").strip() or None
    return {
        "sub": sub,
        "email": email,
        "name": display_name,
        "picture": picture,
    }


def login_or_register_google_user(
    conn: Any,
    google_sub: str,
    email: str,
    display_name: str,
    avatar_url: Optional[str] = None,
) -> tuple[dict[str, Any], str]:
    """Find an existing user by google_sub/email or register a new Google-backed account."""
    clean_email = email.strip().lower()
    row = conn.execute("SELECT * FROM users WHERE google_sub = ?", (google_sub,)).fetchone()
    if not row:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = ? OR LOWER(username) = ?",
            (clean_email, clean_email),
        ).fetchone()

    if row:
        user_id = row["id"]
        next_display = row["display_name"] or (display_name or clean_email.split("@")[0])[:40]
        conn.execute(
            """
            UPDATE users
            SET google_sub = ?, email = ?, avatar_url = COALESCE(?, avatar_url), display_name = ?
            WHERE id = ?
            """,
            (google_sub, clean_email, avatar_url, next_display, user_id),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        token = create_session(conn, user_id)
        return _format_user_dict(updated), token

    clean_display = (display_name or "").strip()[:40] or clean_email.split("@")[0]
    cur = conn.execute(
        """
        INSERT INTO users (
            username, email, google_sub, avatar_url, auth_provider,
            display_name, password_hash, expiry_warn_days, expiry_urgent_days, created_at
        )
        VALUES (?, ?, ?, ?, 'google', ?, 'google_oauth_only', 7, 3, ?)
        """,
        (clean_email, clean_email, google_sub, avatar_url, clean_display, now_iso()),
    )
    user_id = cur.lastrowid
    created = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    token = create_session(conn, user_id)
    return _format_user_dict(created), token
