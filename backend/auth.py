"""Session-based authentication & password hashing using Python standard library."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException, Request, Response

from backend.database import get_connection, now_iso

SESSION_COOKIE_NAME = "smart_inv_session"
SESSION_DAYS = 30
_PBKDF2_ITERS = 200_000


def validate_username(username: str) -> str:
    cleaned = (username or "").strip().lower()
    if len(cleaned) < 2 or len(cleaned) > 32:
        raise ValueError("帳號長度須介於 2 到 32 個字元之間。")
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


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    expires_at = (now + timedelta(days=SESSION_DAYS)).isoformat()
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, expires_at, now.isoformat()),
    )
    return token


def delete_session(conn: sqlite3.Connection, token: str) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def get_user_by_token(conn: sqlite3.Connection, token: str) -> Optional[dict[str, Any]]:
    if not token:
        return None
    row = conn.execute(
        """
        SELECT u.id, u.username, u.display_name, u.expiry_warn_days, u.expiry_urgent_days, s.expires_at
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
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "expiry_warn_days": row["expiry_warn_days"],
        "expiry_urgent_days": row["expiry_urgent_days"],
    }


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


def set_session_cookie(response: Response, token: str) -> None:
    secure_cookie = os.environ.get("COOKIE_SECURE", "").strip().lower() == "true"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def register_user(
    conn: sqlite3.Connection,
    username: str,
    password: str,
    display_name: Optional[str] = None,
) -> tuple[dict[str, Any], str]:
    clean_username = validate_username(username)
    if len(password or "") < 6:
        raise ValueError("密碼長度至少需 6 個字元。")

    existing = conn.execute("SELECT id FROM users WHERE username = ?", (clean_username,)).fetchone()
    if existing:
        raise ValueError("此帳號名稱已被註冊，請換一個名稱或直接登入。")

    clean_display = (display_name or "").strip()[:40] or clean_username
    pw_hash = hash_password(password)
    cur = conn.execute(
        """
        INSERT INTO users (username, display_name, password_hash, expiry_warn_days, expiry_urgent_days, created_at)
        VALUES (?, ?, ?, 7, 3, ?)
        """,
        (clean_username, clean_display, pw_hash, now_iso()),
    )
    user_id = cur.lastrowid
    token = create_session(conn, user_id)
    user = {
        "id": user_id,
        "username": clean_username,
        "display_name": clean_display,
        "expiry_warn_days": 7,
        "expiry_urgent_days": 3,
    }
    return user, token
