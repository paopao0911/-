"""FastAPI application and API routes for SmartInventoryAI (multi-user + mobile receipt ready)."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.auth import (
    clear_session_cookie,
    create_session,
    delete_session,
    extract_token,
    get_current_user,
    get_google_client_id,
    get_optional_user,
    login_or_register_google_user,
    register_user,
    set_session_cookie,
    validate_username,
    verify_google_id_token,
    verify_password,
)
from backend.database import (
    PROJECT_ROOT,
    get_connection,
    get_user_reminder_prefs,
    get_user_thresholds,
    init_db,
    is_postgres,
    normalize_name,
    now_iso,
)
from backend.models import (
    AIAdviceRequest,
    AIChatRequest,
    CATEGORIES,
    ConsumeRequest,
    GoogleLoginRequest,
    HabitConfirmRequest,
    ImportCommitRequest,
    ItemCreate,
    ItemUpdate,
    LoginRequest,
    PurchaseRecordCreate,
    RECOMMENDATION_LABELS,
    RegisterRequest,
    RestockRequest,
    STORAGE_LOCATIONS,
    SettingsUpdate,
    SnoozeAlertRequest,
    TestEmailRequest,
)
from backend.services import (
    ai_service,
    demo_data,
    email_service,
    expiry_service,
    habit_engine,
    import_service,
    reminder_scheduler,
    report_service,
)

STATIC_DIR = PROJECT_ROOT / "static"
UPLOADS_DIR = PROJECT_ROOT / "uploads"


async def _reminder_loop() -> None:
    while True:
        try:
            await reminder_scheduler.process_due_reminders()
        except Exception:
            pass
        await asyncio.sleep(300)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    scheduler_task = None
    if os.environ.get("DISABLE_SCHEDULER", "").strip().lower() != "true":
        scheduler_task = asyncio.create_task(_reminder_loop())
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            with suppress(asyncio.CancelledError):
                await scheduler_task


app = FastAPI(title="SmartInventoryAI", version="2.0.0", lifespan=lifespan)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")


def _format_settings_out(
    warn_days: int,
    urgent_days: int,
    ai_engine: dict[str, Any],
    prefs: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    p = prefs or {}
    return {
        "expiry_warn_days": warn_days,
        "expiry_urgent_days": urgent_days,
        "email_reminders_enabled": bool(p.get("email_reminders_enabled", False)),
        "reminder_email": p.get("reminder_email", ""),
        "reminder_time": p.get("reminder_time", "09:00"),
        "monthly_report_enabled": bool(p.get("monthly_report_enabled", False)),
        "monthly_report_day": int(p.get("monthly_report_day", 1)),
        "ai_engine": ai_engine,
        "email_service": email_service.get_email_sender_status(),
    }


@app.middleware("http")
async def add_static_no_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@app.api_route("/", methods=["GET", "HEAD"])
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": "SmartInventoryAI"}


@app.get("/api/meta")
def get_meta():
    return {
        "categories": CATEGORIES,
        "storage_locations": STORAGE_LOCATIONS,
        "recommendation_labels": RECOMMENDATION_LABELS,
    }


# ---------------- Authentication ---------------- #

@app.get("/api/auth/config")
def auth_config():
    cid = get_google_client_id()
    return {
        "google_client_id": cid or None,
        "google_login_enabled": bool(cid),
        "persistent_db": is_postgres(),
    }


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = get_optional_user(request)
    return {"authenticated": bool(user), "user": user}


@app.post("/api/auth/register", status_code=201)
def auth_register(payload: RegisterRequest, response: Response):
    with get_connection() as conn:
        try:
            user, token = register_user(
                conn=conn,
                username=payload.username,
                password=payload.password,
                display_name=payload.display_name,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    set_session_cookie(response, token, remember_me=payload.remember_me)
    return {"authenticated": True, "user": user}


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, response: Response):
    try:
        clean_username = validate_username(payload.username)
    except ValueError:
        raise HTTPException(status_code=401, detail="信箱／帳號或密碼錯誤。")

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (clean_username, clean_username),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="信箱／帳號或密碼錯誤。")
        if row["password_hash"] == "google_oauth_only":
            raise HTTPException(
                status_code=400,
                detail="此 Gmail 帳號是使用 Google 一鍵登入建立的，請直接點上方「使用 Google 帳號登入」。",
            )
        if not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="信箱／帳號或密碼錯誤。")
        token = create_session(conn, row["id"])
        user = {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "email": row["email"],
            "avatar_url": row["avatar_url"],
            "auth_provider": row["auth_provider"] or "local",
            "expiry_warn_days": row["expiry_warn_days"],
            "expiry_urgent_days": row["expiry_urgent_days"],
        }
    set_session_cookie(response, token, remember_me=payload.remember_me)
    return {"authenticated": True, "user": user}


@app.post("/api/auth/google")
async def auth_google(payload: GoogleLoginRequest, response: Response):
    cid = get_google_client_id()
    if not cid:
        raise HTTPException(status_code=400, detail="伺服器尚未設定 Google 登入（GOOGLE_CLIENT_ID）。")

    try:
        info = await verify_google_id_token(payload.credential, cid)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    with get_connection() as conn:
        user, token = login_or_register_google_user(
            conn=conn,
            google_sub=info["sub"],
            email=info["email"],
            display_name=info["name"],
            avatar_url=info.get("picture"),
        )
    set_session_cookie(response, token, remember_me=payload.remember_me)
    return {"authenticated": True, "user": user}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response):
    token = extract_token(request)
    if token:
        with get_connection() as conn:
            delete_session(conn, token)
    clear_session_cookie(response)
    return {"ok": True}


# ---------------- Dashboard ---------------- #

@app.get("/api/dashboard")
async def get_dashboard(user: dict = Depends(get_current_user)):
    uid = user["id"]
    ai_engine = await ai_service.get_engine_status()
    with get_connection() as conn:
        warn_days, urgent_days = get_user_thresholds(conn, uid)

        active_rows = conn.execute(
            "SELECT * FROM items WHERE user_id = ? AND status = 'active'",
            (uid,),
        ).fetchall()
        expiry_info = expiry_service.get_expiry_reminders(conn, user_id=uid)
        habits = habit_engine.analyze_habits(conn, user_id=uid)

        cat_counts: dict[str, int] = {}
        for row in active_rows:
            cat = row["category"] or "其他居家物品"
            cat_counts[cat] = cat_counts.get(cat, 0) + 1

        habit_counts = {
            "recommend_buy": 0,
            "recommend_small_buy": 0,
            "needs_confirmation": 0,
            "no_need_to_buy": 0,
        }
        for h in habits:
            rec = h["recommendation"]
            if rec in habit_counts:
                habit_counts[rec] += 1

        history_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM purchase_history WHERE user_id = ?",
            (uid,),
        ).fetchone()["cnt"]

        return {
            "kpis": {
                "active_items_count": len(active_rows),
                "expiring_alerts_count": len(expiry_info["alerts"]),
                "expired_count": expiry_info["counts"]["expired"],
                "urgent_expiring_count": expiry_info["counts"]["urgent"],
                "warning_expiring_count": expiry_info["counts"]["warning"],
                "recommend_buy_count": habit_counts["recommend_buy"],
                "recommend_small_buy_count": habit_counts["recommend_small_buy"],
                "needs_confirmation_count": habit_counts["needs_confirmation"],
                "no_need_to_buy_count": habit_counts["no_need_to_buy"],
                "history_count": history_count,
            },
            "expiry_alerts": expiry_info["alerts"][:8],
            "expiry_counts": expiry_info["counts"],
            "habit_counts": habit_counts,
            "top_habits": [
                h for h in habits if h["recommendation"] != "no_need_to_buy"
            ][:8],
            "category_distribution": [
                {"category": k, "count": v}
                for k, v in sorted(cat_counts.items(), key=lambda kv: -kv[1])
            ],
            "settings_summary": _format_settings_out(warn_days, urgent_days, ai_engine),
            "warn_days": warn_days,
            "urgent_days": urgent_days,
        }


# ---------------- Items CRUD & Lifecycle ---------------- #

@app.get("/api/items")
def list_items(
    status: str = Query("active"),
    category: Optional[str] = Query(None),
    storage_location: Optional[str] = Query(None),
    expiry_filter: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    user: dict = Depends(get_current_user),
):
    uid = user["id"]
    with get_connection() as conn:
        warn_days, urgent_days = get_user_thresholds(conn, uid)

        sql = "SELECT * FROM items WHERE user_id = ?"
        params: list[Any] = [uid]
        if status and status != "all":
            sql += " AND status = ?"
            params.append(status)
        if category and category != "all":
            sql += " AND category = ?"
            params.append(category)
        if storage_location and storage_location != "all":
            sql += " AND storage_location = ?"
            params.append(storage_location)
        if q and q.strip():
            like = f"%{q.strip()}%"
            sql += " AND (name LIKE ? OR category LIKE ? OR ai_notes LIKE ?)"
            params.extend([like, like, like])

        rows = conn.execute(sql, params).fetchall()
        enriched = [
            expiry_service.enrich_item_row(r, warn_days=warn_days, urgent_days=urgent_days)
            for r in rows
        ]

        if expiry_filter and expiry_filter != "all":
            if expiry_filter == "expiring":
                enriched = [x for x in enriched if x["expiry_status"] in ("expired", "urgent", "warning")]
            else:
                enriched = [x for x in enriched if x["expiry_status"] == expiry_filter]

        enriched.sort(
            key=lambda x: (
                x.get("_severity_rank", 9),
                x["days_left"] if x["days_left"] is not None else 9999,
                -x["id"],
            )
        )
        for x in enriched:
            x.pop("_severity_rank", None)
        return {"items": enriched, "total": len(enriched)}


@app.post("/api/items", status_code=201)
def create_item(payload: ItemCreate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = now_iso()
    today_str = date.today().isoformat()
    norm = normalize_name(payload.name)
    category = payload.category if payload.category in CATEGORIES else "其他居家物品"
    loc = payload.storage_location if payload.storage_location in STORAGE_LOCATIONS else "常溫儲藏"
    pdate = payload.purchase_date or today_str

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO items (
                user_id, name, normalized_name, category, storage_location, quantity, unit,
                purchase_date, expiry_date, status, ai_confidence, ai_notes, image_url,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                payload.name.strip(),
                norm,
                category,
                loc,
                payload.quantity,
                payload.unit.strip() or "個",
                pdate,
                payload.expiry_date,
                payload.status,
                payload.ai_confidence,
                payload.ai_notes,
                payload.image_url,
                now,
                now,
            ),
        )
        item_id = cur.lastrowid

        if payload.record_purchase_history:
            conn.execute(
                """
                INSERT INTO purchase_history (
                    user_id, item_name, normalized_name, category, quantity, unit,
                    purchase_date, consumed_date, source, explicit_cycle_days, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    payload.name.strip(),
                    norm,
                    category,
                    payload.quantity if payload.quantity > 0 else 1.0,
                    payload.unit.strip() or "個",
                    pdate,
                    today_str if payload.status == "consumed" else None,
                    payload.history_source,
                    payload.explicit_cycle_days,
                    payload.ai_notes,
                    now,
                ),
            )

        warn_days, urgent_days = get_user_thresholds(conn, uid)
        row = conn.execute("SELECT * FROM items WHERE id = ? AND user_id = ?", (item_id, uid)).fetchone()
        item_out = expiry_service.enrich_item_row(row, warn_days=warn_days, urgent_days=urgent_days)
        item_out.pop("_severity_rank", None)
        return item_out


@app.put("/api/items/{item_id}")
def update_item(item_id: int, payload: ItemUpdate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM items WHERE id = ? AND user_id = ?",
            (item_id, uid),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到該物品。")

        updates = payload.model_dump(exclude_unset=True)
        if "name" in updates and updates["name"]:
            updates["name"] = updates["name"].strip()
            updates["normalized_name"] = normalize_name(updates["name"])
        if "category" in updates and updates["category"] not in CATEGORIES:
            updates["category"] = "其他居家物品"
        if "storage_location" in updates and updates["storage_location"] not in STORAGE_LOCATIONS:
            updates["storage_location"] = "常溫儲藏"

        updates["updated_at"] = now_iso()

        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        values = list(updates.values()) + [item_id, uid]
        conn.execute(f"UPDATE items SET {set_clause} WHERE id = ? AND user_id = ?", values)

        warn_days, urgent_days = get_user_thresholds(conn, uid)
        row = conn.execute("SELECT * FROM items WHERE id = ? AND user_id = ?", (item_id, uid)).fetchone()
        item_out = expiry_service.enrich_item_row(row, warn_days=warn_days, urgent_days=urgent_days)
        item_out.pop("_severity_rank", None)
        return item_out


@app.delete("/api/items/{item_id}")
def delete_item(item_id: int, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM items WHERE id = ? AND user_id = ?", (item_id, uid))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到該物品。")
        return {"deleted": True, "id": item_id}


@app.post("/api/items/{item_id}/consume")
def consume_item(item_id: int, payload: ConsumeRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = now_iso()
    cdate = payload.consumed_date or date.today().isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM items WHERE id = ? AND user_id = ?",
            (item_id, uid),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到該物品。")

        current_qty = float(row["quantity"] or 0.0)
        if payload.amount is None or payload.discard:
            new_qty = 0.0
        else:
            new_qty = max(0.0, round(current_qty - payload.amount, 2))

        new_status = "discarded" if payload.discard else ("consumed" if new_qty <= 0 else "active")
        conn.execute(
            "UPDATE items SET quantity = ?, status = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (new_qty, new_status, now, item_id, uid),
        )

        if new_status == "consumed":
            latest_hist = conn.execute(
                """
                SELECT id FROM purchase_history
                WHERE user_id = ? AND normalized_name = ? AND consumed_date IS NULL
                ORDER BY purchase_date DESC, id DESC LIMIT 1
                """,
                (uid, row["normalized_name"]),
            ).fetchone()
            if latest_hist:
                conn.execute(
                    "UPDATE purchase_history SET consumed_date = ? WHERE id = ? AND user_id = ?",
                    (cdate, latest_hist["id"], uid),
                )

        warn_days, urgent_days = get_user_thresholds(conn, uid)
        updated = conn.execute("SELECT * FROM items WHERE id = ? AND user_id = ?", (item_id, uid)).fetchone()
        item_out = expiry_service.enrich_item_row(updated, warn_days=warn_days, urgent_days=urgent_days)
        item_out.pop("_severity_rank", None)
        return item_out


@app.post("/api/items/{item_id}/restock")
def restock_item(item_id: int, payload: RestockRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = now_iso()
    pdate = payload.purchase_date or date.today().isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM items WHERE id = ? AND user_id = ?",
            (item_id, uid),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到該物品。")

        new_qty = round(float(row["quantity"] or 0.0) + payload.quantity, 2)
        exp = payload.expiry_date if payload.expiry_date is not None else row["expiry_date"]
        loc = payload.storage_location if payload.storage_location in STORAGE_LOCATIONS else row["storage_location"]

        conn.execute(
            """
            UPDATE items
            SET quantity = ?, status = 'active', purchase_date = ?, expiry_date = ?, storage_location = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (new_qty, pdate, exp, loc, now, item_id, uid),
        )

        conn.execute(
            """
            INSERT INTO purchase_history (
                user_id, item_name, normalized_name, category, quantity, unit,
                purchase_date, consumed_date, source, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'usage', ?, ?)
            """,
            (
                uid,
                row["name"],
                row["normalized_name"],
                row["category"],
                payload.quantity,
                row["unit"],
                pdate,
                payload.notes or "補貨入庫",
                now,
            ),
        )

        warn_days, urgent_days = get_user_thresholds(conn, uid)
        updated = conn.execute("SELECT * FROM items WHERE id = ? AND user_id = ?", (item_id, uid)).fetchone()
        item_out = expiry_service.enrich_item_row(updated, warn_days=warn_days, urgent_days=urgent_days)
        item_out.pop("_severity_rank", None)
        return item_out


# ---------------- Habits & Recommendations ---------------- #

@app.get("/api/habits")
def list_habits(
    recommendation: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    user: dict = Depends(get_current_user),
):
    uid = user["id"]
    with get_connection() as conn:
        habits = habit_engine.analyze_habits(conn, user_id=uid)
        counts = {
            "all": len(habits),
            "recommend_buy": sum(1 for h in habits if h["recommendation"] == "recommend_buy"),
            "recommend_small_buy": sum(1 for h in habits if h["recommendation"] == "recommend_small_buy"),
            "needs_confirmation": sum(1 for h in habits if h["recommendation"] == "needs_confirmation"),
            "no_need_to_buy": sum(1 for h in habits if h["recommendation"] == "no_need_to_buy"),
        }
        filtered = habits
        if recommendation and recommendation != "all":
            filtered = [h for h in filtered if h["recommendation"] == recommendation]
        if q and q.strip():
            qs = q.strip().lower()
            filtered = [
                h for h in filtered
                if qs in h["item_name"].lower() or qs in h["category"].lower()
            ]
        return {"habits": filtered, "counts": counts}


@app.get("/api/habits/{normalized_name}/history")
def get_item_habit_history(normalized_name: str, user: dict = Depends(get_current_user)):
    uid = user["id"]
    norm = normalize_name(normalized_name)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM purchase_history
            WHERE user_id = ? AND normalized_name = ?
            ORDER BY purchase_date DESC, id DESC
            """,
            (uid, norm),
        ).fetchall()
        habits = habit_engine.analyze_habits(conn, user_id=uid)
        summary = next((h for h in habits if h["normalized_name"] == norm), None)
        return {
            "summary": summary,
            "history": [dict(r) for r in rows],
        }


@app.post("/api/habits/confirm")
def confirm_habit_status(payload: HabitConfirmRequest, user: dict = Depends(get_current_user)):
    """Resolve a '請使用者確認' item for the current user."""
    uid = user["id"]
    norm = normalize_name(payload.normalized_name)
    now = now_iso()
    today_str = date.today().isoformat()

    with get_connection() as conn:
        active_items = conn.execute(
            "SELECT * FROM items WHERE user_id = ? AND normalized_name = ? AND status = 'active' ORDER BY id DESC",
            (uid, norm),
        ).fetchall()
        any_hist = conn.execute(
            "SELECT * FROM purchase_history WHERE user_id = ? AND normalized_name = ? ORDER BY purchase_date DESC, id DESC LIMIT 1",
            (uid, norm),
        ).fetchone()

        if not active_items and not any_hist:
            raise HTTPException(status_code=404, detail="找不到該品項紀錄。")

        if payload.action == "mark_consumed":
            cdate = payload.consumed_date or today_str
            conn.execute(
                "UPDATE items SET quantity = 0, status = 'consumed', updated_at = ? WHERE user_id = ? AND normalized_name = ? AND status = 'active'",
                (now, uid, norm),
            )
            if any_hist:
                conn.execute(
                    "UPDATE purchase_history SET consumed_date = ? WHERE id = ? AND user_id = ?",
                    (cdate, any_hist["id"], uid),
                )
        elif payload.action == "confirm_stock":
            qty = payload.actual_stock if payload.actual_stock is not None else 1.0
            if active_items:
                primary_id = active_items[0]["id"]
                conn.execute(
                    "UPDATE items SET quantity = ?, status = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                    (qty, "active" if qty > 0 else "consumed", now, primary_id, uid),
                )
                for extra in active_items[1:]:
                    conn.execute(
                        "UPDATE items SET quantity = 0, status = 'consumed', updated_at = ? WHERE id = ? AND user_id = ?",
                        (now, extra["id"], uid),
                    )
            elif qty > 0 and any_hist:
                conn.execute(
                    """
                    INSERT INTO items (
                        user_id, name, normalized_name, category, storage_location, quantity, unit,
                        purchase_date, status, ai_notes, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, '常溫儲藏', ?, ?, ?, 'active', '使用者手動確認庫存', ?, ?)
                    """,
                    (
                        uid,
                        any_hist["item_name"],
                        norm,
                        any_hist["category"] or "其他居家物品",
                        qty,
                        any_hist["unit"] or "個",
                        any_hist["purchase_date"],
                        now,
                        now,
                    ),
                )
            if payload.explicit_cycle_days and any_hist:
                conn.execute(
                    "UPDATE purchase_history SET explicit_cycle_days = ? WHERE id = ? AND user_id = ?",
                    (payload.explicit_cycle_days, any_hist["id"], uid),
                )
        elif payload.action == "set_cycle":
            if not payload.explicit_cycle_days:
                raise HTTPException(status_code=400, detail="請提供有效的購買週期天數。")
            if any_hist:
                conn.execute(
                    "UPDATE purchase_history SET explicit_cycle_days = ?, notes = COALESCE(?, notes) WHERE id = ? AND user_id = ?",
                    (payload.explicit_cycle_days, payload.notes, any_hist["id"], uid),
                )
            elif active_items:
                it = active_items[0]
                conn.execute(
                    """
                    INSERT INTO purchase_history (
                        user_id, item_name, normalized_name, category, quantity, unit,
                        purchase_date, source, explicit_cycle_days, notes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'initial', ?, ?, ?)
                    """,
                    (
                        uid,
                        it["name"],
                        norm,
                        it["category"],
                        it["quantity"] if it["quantity"] > 0 else 1.0,
                        it["unit"],
                        it["purchase_date"] or today_str,
                        payload.explicit_cycle_days,
                        payload.notes or "使用者設定週期",
                        now,
                    ),
                )

        habits = habit_engine.analyze_habits(conn, user_id=uid)
        updated = next((h for h in habits if h["normalized_name"] == norm), None)
        return {"ok": True, "habit": updated}


# ---------------- Purchase History ---------------- #

@app.get("/api/history")
def list_history(
    source: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    user: dict = Depends(get_current_user),
):
    uid = user["id"]
    with get_connection() as conn:
        sql = "SELECT * FROM purchase_history WHERE user_id = ?"
        params: list[Any] = [uid]
        if source and source != "all":
            sql += " AND source = ?"
            params.append(source)
        if q and q.strip():
            like = f"%{q.strip()}%"
            sql += " AND (item_name LIKE ? OR category LIKE ? OR notes LIKE ?)"
            params.extend([like, like, like])
        sql += " ORDER BY purchase_date DESC, id DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        return {"history": [dict(r) for r in rows]}


@app.post("/api/history", status_code=201)
def create_history_record(payload: PurchaseRecordCreate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = now_iso()
    norm = normalize_name(payload.item_name)
    cat = payload.category if payload.category in CATEGORIES else "其他居家物品"
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO purchase_history (
                user_id, item_name, normalized_name, category, quantity, unit,
                purchase_date, consumed_date, source, explicit_cycle_days, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                payload.item_name.strip(),
                norm,
                cat,
                payload.quantity,
                payload.unit.strip() or "個",
                payload.purchase_date,
                payload.consumed_date,
                payload.source,
                payload.explicit_cycle_days,
                payload.notes,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM purchase_history WHERE id = ? AND user_id = ?", (cur.lastrowid, uid)).fetchone()
        return dict(row)


@app.delete("/api/history")
def clear_all_history(
    source: Optional[str] = Query(None),
    user: dict = Depends(get_current_user),
):
    """Clear all purchase_history records for the current user (active items are preserved)."""
    uid = user["id"]
    with get_connection() as conn:
        if source in ("initial", "usage"):
            cur = conn.execute(
                "DELETE FROM purchase_history WHERE user_id = ? AND source = ?",
                (uid, source),
            )
        else:
            cur = conn.execute(
                "DELETE FROM purchase_history WHERE user_id = ?",
                (uid,),
            )
        return {"ok": True, "deleted_count": cur.rowcount}


@app.delete("/api/history/{record_id}")
def delete_history_record(record_id: int, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM purchase_history WHERE id = ? AND user_id = ?", (record_id, uid))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="找不到該筆歷史紀錄。")
        return {"deleted": True, "id": record_id}


# ---------------- Reminders ---------------- #

@app.get("/api/reminders")
def get_reminders(user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        expiry_data = expiry_service.get_expiry_reminders(conn, user_id=uid)
        habits = habit_engine.analyze_habits(conn, user_id=uid)
        restock_alerts = [
            h for h in habits
            if h["recommendation"] in ("recommend_buy", "recommend_small_buy", "needs_confirmation")
        ]
        return {
            "expiry_alerts": expiry_data["alerts"],
            "expiry_counts": expiry_data["counts"],
            "habit_alerts": restock_alerts,
            "total_attention": len(expiry_data["alerts"]) + len(restock_alerts),
        }


@app.post("/api/reminders/snooze")
def snooze_reminder(payload: SnoozeAlertRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    until_date = (date.today() + timedelta(days=payload.days)).isoformat()
    now = now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO alert_states (user_id, alert_key, snoozed_until, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, alert_key) DO UPDATE SET snoozed_until = excluded.snoozed_until, updated_at = excluded.updated_at
            """,
            (uid, payload.alert_key, until_date, now),
        )
        return {"ok": True, "alert_key": payload.alert_key, "snoozed_until": until_date}


# ---------------- Background AI Recognition & Advice ---------------- #

@app.get("/api/ai/status")
async def ai_status():
    return await ai_service.get_engine_status()


@app.post("/api/ai/recognize")
async def ai_recognize(
    image: Optional[UploadFile] = File(default=None),
    text: Optional[str] = Form(default=None),
    mode: str = Form(default="auto"),
    _user: dict = Depends(get_current_user),
):
    image_bytes: Optional[bytes] = None
    mime_type: Optional[str] = None
    image_url: Optional[str] = None

    if image is not None and image.filename:
        image_bytes = await image.read()
        if len(image_bytes) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="圖片檔案過大，請上傳 10MB 以內的圖片。")
        if image_bytes:
            mime_type = image.content_type or "image/jpeg"
            ext = Path(image.filename).suffix.lower() or ".jpg"
            if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                ext = ".jpg"
            saved_name = f"{uuid.uuid4().hex}{ext}"
            (UPLOADS_DIR / saved_name).write_bytes(image_bytes)
            image_url = f"/uploads/{saved_name}"

    if not image_bytes and not (text and text.strip()):
        raise HTTPException(status_code=400, detail="請上傳物品照片或輸入文字描述。")

    clean_mode = mode if mode in ("auto", "receipt", "item") else "auto"
    try:
        result = await ai_service.recognize_items(
            image_bytes=image_bytes,
            mime_type=mime_type,
            text=text,
            mode=clean_mode,
        )
    except ai_service.AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result["image_url"] = image_url
    return result


@app.post("/api/ai/advice")
async def ai_advice(payload: AIAdviceRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        expiry_data = expiry_service.get_expiry_reminders(conn, user_id=uid)
        habits = habit_engine.analyze_habits(conn, user_id=uid)

    try:
        return await ai_service.generate_ai_advice(
            expiring_alerts=expiry_data["alerts"],
            habits=habits,
            focus=payload.focus,
        )
    except ai_service.AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/ai/chat")
async def ai_chat(payload: AIChatRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        warn_days, urgent_days = get_user_thresholds(conn, uid)
        rows = conn.execute(
            "SELECT * FROM items WHERE user_id = ? AND status = 'active' ORDER BY expiry_date ASC, id DESC",
            (uid,),
        ).fetchall()
        active_items = [
            expiry_service.enrich_item_row(r, warn_days=warn_days, urgent_days=urgent_days)
            for r in rows
        ]
        expiry_data = expiry_service.get_expiry_reminders(conn, user_id=uid)
        habits = habit_engine.analyze_habits(conn, user_id=uid)

    history_dicts = [{"role": m.role, "content": m.content} for m in payload.history]
    return await ai_service.chat_with_inventory(
        question=payload.message,
        active_items=active_items,
        expiring_alerts=expiry_data["alerts"],
        habits=habits,
        history=history_dicts,
    )


# ---------------- Settings, Gmail Reminders & Monthly Reports ---------------- #

@app.get("/api/settings")
async def get_settings(user: dict = Depends(get_current_user)):
    ai_engine = await ai_service.get_engine_status()
    with get_connection() as conn:
        prefs = get_user_reminder_prefs(conn, user["id"])
        return _format_settings_out(
            prefs["expiry_warn_days"],
            prefs["expiry_urgent_days"],
            ai_engine,
            prefs=prefs,
        )


@app.put("/api/settings")
async def update_settings(payload: SettingsUpdate, user: dict = Depends(get_current_user)):
    uid = user["id"]
    updates = payload.model_dump(exclude_unset=True)
    ai_engine = await ai_service.get_engine_status()

    if "reminder_email" in updates and updates["reminder_email"] is not None:
        cleaned_email = updates["reminder_email"].strip().lower()
        if cleaned_email and ("@" not in cleaned_email or "." not in cleaned_email.split("@")[-1]):
            raise HTTPException(status_code=400, detail="請填入正確的 Gmail 信箱格式。")
        updates["reminder_email"] = cleaned_email

    with get_connection() as conn:
        if "expiry_warn_days" in updates and updates["expiry_warn_days"] is not None:
            conn.execute(
                "UPDATE users SET expiry_warn_days = ? WHERE id = ?",
                (int(updates["expiry_warn_days"]), uid),
            )
        if "expiry_urgent_days" in updates and updates["expiry_urgent_days"] is not None:
            conn.execute(
                "UPDATE users SET expiry_urgent_days = ? WHERE id = ?",
                (int(updates["expiry_urgent_days"]), uid),
            )
        if "email_reminders_enabled" in updates and updates["email_reminders_enabled"] is not None:
            conn.execute(
                "UPDATE users SET email_reminders_enabled = ? WHERE id = ?",
                (1 if updates["email_reminders_enabled"] else 0, uid),
            )
        if "reminder_email" in updates and updates["reminder_email"] is not None:
            conn.execute(
                "UPDATE users SET reminder_email = ? WHERE id = ?",
                (updates["reminder_email"], uid),
            )
        if "reminder_time" in updates and updates["reminder_time"] is not None:
            conn.execute(
                "UPDATE users SET reminder_time = ? WHERE id = ?",
                (updates["reminder_time"], uid),
            )
        if "monthly_report_enabled" in updates and updates["monthly_report_enabled"] is not None:
            conn.execute(
                "UPDATE users SET monthly_report_enabled = ? WHERE id = ?",
                (1 if updates["monthly_report_enabled"] else 0, uid),
            )
        if "monthly_report_day" in updates and updates["monthly_report_day"] is not None:
            conn.execute(
                "UPDATE users SET monthly_report_day = ? WHERE id = ?",
                (int(updates["monthly_report_day"]), uid),
            )
        prefs = get_user_reminder_prefs(conn, uid)
        return _format_settings_out(
            prefs["expiry_warn_days"],
            prefs["expiry_urgent_days"],
            ai_engine,
            prefs=prefs,
        )


@app.get("/api/reports/monthly")
async def get_monthly_report(user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        report = report_service.build_monthly_consumer_report(conn, user_id=uid)
    report = await report_service.enrich_report_with_ai_summary(report)
    return report


@app.post("/api/reminders/send-test")
async def send_test_reminder_email(
    payload: TestEmailRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid = user["id"]
    with get_connection() as conn:
        prefs = get_user_reminder_prefs(conn, uid)
        target_email = (prefs.get("reminder_email") or user.get("email") or "").strip()
        if "@" not in target_email:
            raise HTTPException(status_code=400, detail="請先在提醒設定填入要收信的 Gmail 信箱。")

        app_url = os.environ.get("APP_BASE_URL", "").strip() or str(request.base_url).rstrip("/")
        display_name = user.get("display_name") or target_email.split("@")[0]

        if payload.kind == "monthly":
            report = report_service.build_monthly_consumer_report(conn, user_id=uid)
        else:
            expiry_data = expiry_service.get_expiry_reminders(conn, user_id=uid)
            habits = habit_engine.analyze_habits(conn, user_id=uid)

    if payload.kind == "monthly":
        report = await report_service.enrich_report_with_ai_summary(report)
        subject, text_body, html_body = report_service.render_monthly_report_email(
            display_name=display_name,
            report=report,
            app_url=app_url,
        )
    else:
        subject, text_body, html_body = report_service.render_daily_reminder_email(
            display_name=display_name,
            expiry_alerts=expiry_data["alerts"],
            habit_alerts=habits,
            app_url=app_url,
        )

    sender_status = email_service.get_email_sender_status()
    if not sender_status["configured"]:
        return {
            "sent": False,
            "reason": "網站尚未連接寄信通道，以下先為您預覽實際寄出的信件內容。",
            "to": target_email,
            "subject": subject,
            "text_body": text_body,
            "preview_html": html_body,
        }

    try:
        delivery = await email_service.send_email(target_email, subject, text_body, html_body)
    except email_service.EmailDeliveryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {
        "sent": True,
        "provider": delivery["provider"],
        "to": target_email,
        "subject": subject,
        "text_body": text_body,
        "preview_html": html_body,
    }


@app.api_route("/api/cron/run-reminders", methods=["GET", "POST"])
async def trigger_due_reminders(request: Request, secret: Optional[str] = Query(None)):
    expected = os.environ.get("CRON_SECRET", "").strip()
    if expected:
        supplied = (secret or request.headers.get("X-Cron-Secret") or "").strip()
        if supplied != expected:
            raise HTTPException(status_code=403, detail="Forbidden")
    base_url = os.environ.get("APP_BASE_URL", "").strip() or str(request.base_url).rstrip("/")
    return await reminder_scheduler.process_due_reminders(app_url=base_url)


# ---------------- Import / Export / Templates / Demo ---------------- #

@app.post("/api/import/preview")
async def preview_import(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="上傳的檔案是空的。")
    try:
        return import_service.parse_uploaded_file(file.filename or "upload.csv", content, user_id=user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"檔案解析失敗：{exc}") from exc


@app.post("/api/import/commit")
def commit_import(payload: ImportCommitRequest, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        try:
            return import_service.commit_import(
                conn=conn,
                preview_token=payload.preview_token,
                mapping=payload.mapping,
                source=payload.source,
                sync_to_inventory=payload.sync_to_inventory,
                inline_records=payload.records,
                user_id=user["id"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/templates/{fmt}")
def download_template(fmt: str):
    try:
        data, media_type, filename = import_service.generate_template(fmt)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/export/{fmt}")
def export_data(fmt: str, user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        items = [dict(r) for r in conn.execute("SELECT * FROM items WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()]
        history = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM purchase_history WHERE user_id = ? ORDER BY purchase_date DESC, id DESC",
                (uid,),
            ).fetchall()
        ]
        habits = habit_engine.analyze_habits(conn, user_id=uid)

    fmt_lower = fmt.lower()
    if fmt_lower == "json":
        payload = json.dumps(
            {"items": items, "purchase_history": history, "habit_analysis": habits},
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        return Response(
            content=payload,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="smart_inventory_export.json"'},
        )
    if fmt_lower == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["品名", "分類", "數量", "單位", "購買日期", "用完日期", "來源", "設定週期(天)", "備註"])
        for h in history:
            writer.writerow([
                h["item_name"],
                h["category"] or "",
                h["quantity"],
                h["unit"],
                h["purchase_date"],
                h["consumed_date"] or "",
                "初始資料" if h["source"] == "initial" else "使用後紀錄",
                h["explicit_cycle_days"] or "",
                h["notes"] or "",
            ])
        return Response(
            content=buf.getvalue().encode("utf-8-sig"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="purchase_history_export.csv"'},
        )
    raise HTTPException(status_code=400, detail="僅支援 json 或 csv 匯出格式。")


@app.post("/api/demo/load")
def load_demo(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        counts = demo_data.load_demo_data(conn, user_id=user["id"])
        return {"ok": True, **counts}


@app.post("/api/demo/reset")
def reset_data(user: dict = Depends(get_current_user)):
    uid = user["id"]
    with get_connection() as conn:
        conn.execute("DELETE FROM items WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM purchase_history WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM alert_states WHERE user_id = ?", (uid,))
        return {"ok": True}
