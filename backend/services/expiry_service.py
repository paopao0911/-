"""Expiry evaluation and reminder service."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Any, Optional

from backend.database import get_user_thresholds


def parse_iso_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def evaluate_item_expiry(
    item: dict[str, Any] | sqlite3.Row,
    warn_days: int = 7,
    urgent_days: int = 3,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Classify an item's expiry urgency and compute remaining days."""
    ref_today = today or date.today()
    expiry_str = item["expiry_date"] if isinstance(item, sqlite3.Row) else item.get("expiry_date")
    exp_date = parse_iso_date(expiry_str)

    if exp_date is None:
        return {
            "days_left": None,
            "expiry_status": "unknown",
            "expiry_label": "未設效期",
            "severity_rank": 4,
        }

    days_left = (exp_date - ref_today).days
    if days_left < 0:
        return {
            "days_left": days_left,
            "expiry_status": "expired",
            "expiry_label": f"已過期 {abs(days_left)} 天",
            "severity_rank": 0,
        }
    if days_left == 0:
        return {
            "days_left": 0,
            "expiry_status": "urgent",
            "expiry_label": "今天到期",
            "severity_rank": 1,
        }
    if days_left <= urgent_days:
        return {
            "days_left": days_left,
            "expiry_status": "urgent",
            "expiry_label": f"剩 {days_left} 天到期（緊急）",
            "severity_rank": 1,
        }
    if days_left <= warn_days:
        return {
            "days_left": days_left,
            "expiry_status": "warning",
            "expiry_label": f"剩 {days_left} 天到期（注意）",
            "severity_rank": 2,
        }
    return {
        "days_left": days_left,
        "expiry_status": "safe",
        "expiry_label": f"還有 {days_left} 天",
        "severity_rank": 3,
    }


def enrich_item_row(
    row: sqlite3.Row,
    warn_days: int = 7,
    urgent_days: int = 3,
    today: Optional[date] = None,
) -> dict[str, Any]:
    data = dict(row)
    ev = evaluate_item_expiry(data, warn_days=warn_days, urgent_days=urgent_days, today=today)
    data["days_left"] = ev["days_left"]
    data["expiry_status"] = ev["expiry_status"]
    data["expiry_label"] = ev["expiry_label"]
    data["_severity_rank"] = ev["severity_rank"]
    return data


def get_expiry_reminders(
    conn: sqlite3.Connection,
    user_id: int = 1,
    today: Optional[date] = None,
    include_snoozed: bool = False,
) -> dict[str, Any]:
    """Return active items for the given user that are expired, urgent, or approaching expiry."""
    ref_today = today or date.today()
    warn_days, urgent_days = get_user_thresholds(conn, user_id)

    snoozed_keys: set[str] = set()
    if not include_snoozed:
        alert_rows = conn.execute(
            "SELECT alert_key, snoozed_until FROM alert_states WHERE user_id = ? AND snoozed_until IS NOT NULL",
            (user_id,),
        ).fetchall()
        for ar in alert_rows:
            until_date = parse_iso_date(ar["snoozed_until"])
            if until_date and until_date >= ref_today:
                snoozed_keys.add(ar["alert_key"])

    rows = conn.execute(
        "SELECT * FROM items WHERE user_id = ? AND status = 'active' ORDER BY expiry_date ASC, id DESC",
        (user_id,),
    ).fetchall()

    alerts: list[dict[str, Any]] = []
    counts = {"expired": 0, "urgent": 0, "warning": 0, "safe": 0, "unknown": 0}

    for row in rows:
        item = enrich_item_row(row, warn_days=warn_days, urgent_days=urgent_days, today=ref_today)
        status = item["expiry_status"]
        counts[status] = counts.get(status, 0) + 1
        if status in ("expired", "urgent", "warning"):
            alert_key = f"expiry:{item['id']}"
            if alert_key in snoozed_keys:
                continue
            item.pop("_severity_rank", None)
            alerts.append(
                {
                    "alert_key": alert_key,
                    "item_id": item["id"],
                    "name": item["name"],
                    "normalized_name": item["normalized_name"],
                    "category": item["category"],
                    "storage_location": item["storage_location"],
                    "quantity": item["quantity"],
                    "unit": item["unit"],
                    "expiry_date": item["expiry_date"],
                    "days_left": item["days_left"],
                    "expiry_status": status,
                    "expiry_label": item["expiry_label"],
                }
            )

    alerts.sort(key=lambda x: (x["days_left"] if x["days_left"] is not None else 9999))
    return {
        "alerts": alerts,
        "counts": counts,
        "warn_days": warn_days,
        "urgent_days": urgent_days,
    }
