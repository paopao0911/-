"""Scheduled Gmail reminder & monthly consumer tendency report dispatcher."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from backend.database import get_connection
from backend.services import email_service, expiry_service, habit_engine, report_service

TAIPEI_TZ = timezone(timedelta(hours=8))


async def process_due_reminders(
    now_taipei: Optional[datetime] = None,
    app_url: str = "",
) -> dict[str, Any]:
    """Check all users' reminder time/day preferences and dispatch any due daily/monthly emails."""
    sender_status = email_service.get_email_sender_status()
    if not sender_status["configured"]:
        return {
            "ok": True,
            "skipped_reason": "email_not_configured",
            "checked_users": 0,
            "daily_sent": 0,
            "monthly_sent": 0,
            "errors": [],
        }

    ref_now = now_taipei or datetime.now(TAIPEI_TZ)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=TAIPEI_TZ)
    else:
        ref_now = ref_now.astimezone(TAIPEI_TZ)

    today_date = ref_now.date()
    today_str = today_date.isoformat()
    current_ym = ref_now.strftime("%Y-%m")
    current_hhmm = ref_now.strftime("%H:%M")
    effective_url = app_url or os.environ.get("APP_BASE_URL", "").strip()

    with get_connection() as conn:
        user_rows = conn.execute(
            """
            SELECT id, username, email, display_name, reminder_email,
                   email_reminders_enabled, reminder_time,
                   monthly_report_enabled, monthly_report_day,
                   last_daily_email_date, last_monthly_report_month
            FROM users
            WHERE email_reminders_enabled = 1 OR monthly_report_enabled = 1
            """
        ).fetchall()

        users = [dict(r) for r in user_rows]

    daily_sent = 0
    monthly_sent = 0
    errors: list[str] = []

    for u in users:
        uid = u["id"]
        target_email = (
            (u.get("reminder_email") or "").strip()
            or (u.get("email") or "").strip()
            or (u["username"] if "@" in (u.get("username") or "") else "")
        )
        if "@" not in target_email:
            continue

        sched_time = (u.get("reminder_time") or "09:00").strip()
        if current_hhmm < sched_time:
            continue

        display_name = u.get("display_name") or target_email.split("@")[0]

        # 1. Daily expiry + buy reminder
        if bool(u.get("email_reminders_enabled")) and u.get("last_daily_email_date") != today_str:
            with get_connection() as conn:
                expiry_data = expiry_service.get_expiry_reminders(conn, user_id=uid, today=today_date)
                habits = habit_engine.analyze_habits(conn, user_id=uid, today=today_date)
            buy_alerts = [
                h for h in habits if h.get("recommendation") in ("recommend_buy", "recommend_small_buy")
            ]
            if expiry_data["alerts"] or buy_alerts:
                subject, text_body, html_body = report_service.render_daily_reminder_email(
                    display_name=display_name,
                    expiry_alerts=expiry_data["alerts"],
                    habit_alerts=habits,
                    app_url=effective_url,
                )
                try:
                    await email_service.send_email(target_email, subject, text_body, html_body)
                    with get_connection() as conn:
                        conn.execute(
                            "UPDATE users SET last_daily_email_date = ? WHERE id = ?",
                            (today_str, uid),
                        )
                    daily_sent += 1
                except Exception as exc:
                    errors.append(f"user {uid} daily: {exc}")

        # 2. Monthly consumer tendency report
        report_day = int(u.get("monthly_report_day") or 1)
        if (
            bool(u.get("monthly_report_enabled"))
            and ref_now.day >= report_day
            and u.get("last_monthly_report_month") != current_ym
        ):
            with get_connection() as conn:
                report = report_service.build_monthly_consumer_report(conn, user_id=uid, today=today_date)
            report = await report_service.enrich_report_with_ai_summary(report)
            subject, text_body, html_body = report_service.render_monthly_report_email(
                display_name=display_name,
                report=report,
                app_url=effective_url,
            )
            try:
                await email_service.send_email(target_email, subject, text_body, html_body)
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE users SET last_monthly_report_month = ? WHERE id = ?",
                        (current_ym, uid),
                    )
                monthly_sent += 1
            except Exception as exc:
                errors.append(f"user {uid} monthly: {exc}")

    return {
        "ok": True,
        "checked_users": len(users),
        "daily_sent": daily_sent,
        "monthly_sent": monthly_sent,
        "errors": errors,
    }
