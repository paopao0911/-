"""AI purchasing habit & frequency engine with initial + post-usage Bayesian blending."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Optional

from backend.database import get_user_thresholds
from backend.models import RECOMMENDATION_LABELS
from backend.services.expiry_service import evaluate_item_expiry, parse_iso_date


def _weighted_recent_average(values: list[float], decay: float = 0.72) -> float:
    """Compute recency-weighted average where the last element is the newest."""
    if not values:
        return 0.0
    total_weight = 0.0
    weighted_sum = 0.0
    n = len(values)
    for idx, val in enumerate(values):
        age = n - 1 - idx
        w = decay**age
        weighted_sum += val * w
        total_weight += w
    return weighted_sum / total_weight if total_weight > 0 else float(sum(values)) / len(values)


def _extract_intervals(records: list[dict[str, Any]]) -> list[float]:
    """Extract positive purchase-to-purchase and purchase-to-consumption intervals in days."""
    intervals: list[float] = []
    dated = []
    for r in records:
        pdate = parse_iso_date(r.get("purchase_date"))
        cdate = parse_iso_date(r.get("consumed_date"))
        if pdate is not None:
            dated.append((pdate, cdate))

    dated.sort(key=lambda pair: pair[0])

    for i in range(1, len(dated)):
        diff = (dated[i][0] - dated[i - 1][0]).days
        if diff > 0:
            intervals.append(float(diff))

    for pdate, cdate in dated:
        if cdate is not None:
            cdiff = (cdate - pdate).days
            if cdiff > 0:
                intervals.append(float(cdiff))

    return intervals


def analyze_habits(
    conn: sqlite3.Connection,
    user_id: int = 1,
    today: Optional[date] = None,
) -> list[dict[str, Any]]:
    """Analyze purchasing habits for a single user across initial baseline and post-usage records."""
    ref_today = today or date.today()
    warn_days, urgent_days = get_user_thresholds(conn, user_id)

    history_rows = conn.execute(
        "SELECT * FROM purchase_history WHERE user_id = ? ORDER BY purchase_date ASC, id ASC",
        (user_id,),
    ).fetchall()
    item_rows = conn.execute(
        "SELECT * FROM items WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    ).fetchall()

    history_by_norm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in history_rows:
        history_by_norm[row["normalized_name"]].append(dict(row))

    items_by_norm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in item_rows:
        items_by_norm[row["normalized_name"]].append(dict(row))

    all_norms = set(history_by_norm.keys()) | set(items_by_norm.keys())
    results: list[dict[str, Any]] = []

    rec_rank = {
        "recommend_buy": 0,
        "recommend_small_buy": 1,
        "needs_confirmation": 2,
        "no_need_to_buy": 3,
    }

    for norm in all_norms:
        hist = history_by_norm.get(norm, [])
        inv = items_by_norm.get(norm, [])

        # Determine display name, category, and unit
        display_name = ""
        category = "其他居家物品"
        unit = "個"
        if inv:
            display_name = inv[0]["name"]
            category = inv[0]["category"] or category
            unit = inv[0]["unit"] or unit
        if hist:
            display_name = hist[-1]["item_name"] or display_name
            if hist[-1].get("category"):
                category = hist[-1]["category"]
            if hist[-1].get("unit"):
                unit = hist[-1]["unit"]

        # Active non-expired stock and expiry breakdown
        current_stock = 0.0
        expiring_soon_qty = 0.0
        urgent_expiring_qty = 0.0
        latest_item_update_date: Optional[date] = None
        latest_item_purchase_date: Optional[date] = None

        for it in inv:
            if it.get("updated_at") and it.get("updated_at") != it.get("created_at"):
                udate = parse_iso_date(it["updated_at"][:10])
                if udate and (latest_item_update_date is None or udate > latest_item_update_date):
                    latest_item_update_date = udate
            if it.get("purchase_date"):
                pdate = parse_iso_date(it["purchase_date"])
                if pdate and (latest_item_purchase_date is None or pdate > latest_item_purchase_date):
                    latest_item_purchase_date = pdate

            if it.get("status") != "active":
                continue
            qty = float(it.get("quantity") or 0.0)
            if qty <= 0:
                continue
            ev = evaluate_item_expiry(it, warn_days=warn_days, urgent_days=urgent_days, today=ref_today)
            if ev["expiry_status"] == "expired":
                continue
            current_stock += qty
            if ev["expiry_status"] in ("urgent", "warning"):
                expiring_soon_qty += qty
            if ev["expiry_status"] == "urgent":
                urgent_expiring_qty += qty

        initial_records = [r for r in hist if r.get("source") == "initial"]
        usage_records = [r for r in hist if r.get("source") != "initial"]

        # 1. Initial cycle calculation
        explicit_initial_cycles = [
            float(r["explicit_cycle_days"])
            for r in initial_records
            if r.get("explicit_cycle_days") and float(r["explicit_cycle_days"]) > 0
        ]
        initial_cycle_days: Optional[float] = None
        if explicit_initial_cycles:
            initial_cycle_days = sum(explicit_initial_cycles) / len(explicit_initial_cycles)
        else:
            init_intervals = _extract_intervals(initial_records)
            if init_intervals:
                initial_cycle_days = sum(init_intervals) / len(init_intervals)

        # 2. Post-usage cycle calculation (include bridge from last initial purchase to first usage purchase)
        explicit_usage_cycles = [
            float(r["explicit_cycle_days"])
            for r in usage_records
            if r.get("explicit_cycle_days") and float(r["explicit_cycle_days"]) > 0
        ]
        usage_intervals = _extract_intervals(usage_records)

        init_dates = sorted(
            d for d in (parse_iso_date(r.get("purchase_date")) for r in initial_records) if d is not None
        )
        usage_dates = sorted(
            d for d in (parse_iso_date(r.get("purchase_date")) for r in usage_records) if d is not None
        )
        if init_dates and usage_dates:
            bridge_days = (usage_dates[0] - init_dates[-1]).days
            if bridge_days > 0:
                usage_intervals.insert(0, float(bridge_days))

        combined_usage_samples = usage_intervals + explicit_usage_cycles
        usage_cycle_days: Optional[float] = None
        n_usage = len(combined_usage_samples)
        if n_usage > 0:
            usage_cycle_days = _weighted_recent_average(combined_usage_samples, decay=0.72)

        # 3. Blend initial baseline + post-usage observed frequency
        blended_cycle_days: Optional[float] = None
        usage_weight = 0.0
        if initial_cycle_days is not None and usage_cycle_days is not None:
            usage_weight = min(0.85, n_usage / (n_usage + 2.0))
            blended_cycle_days = (1.0 - usage_weight) * initial_cycle_days + usage_weight * usage_cycle_days
        elif usage_cycle_days is not None:
            usage_weight = 1.0
            blended_cycle_days = usage_cycle_days
        elif initial_cycle_days is not None:
            usage_weight = 0.0
            blended_cycle_days = initial_cycle_days

        # Average purchase quantity and last purchase date
        qtys = [float(r["quantity"]) for r in hist if r.get("quantity") and float(r["quantity"]) > 0]
        if not qtys:
            qtys = [float(it["quantity"]) for it in inv if it.get("quantity") and float(it["quantity"]) > 0]
        avg_purchase_qty = round(sum(qtys) / len(qtys), 2) if qtys else 1.0

        all_purchase_dates = [
            d for d in (parse_iso_date(r.get("purchase_date")) for r in hist) if d is not None
        ]
        if latest_item_purchase_date is not None:
            all_purchase_dates.append(latest_item_purchase_date)
        last_purchase_date = max(all_purchase_dates) if all_purchase_dates else None

        # Check latest consumption event
        last_consumed_date: Optional[date] = None
        for r in hist:
            cd = parse_iso_date(r.get("consumed_date"))
            if cd and (last_consumed_date is None or cd > last_consumed_date):
                last_consumed_date = cd

        days_since_last: Optional[int] = (
            (ref_today - last_purchase_date).days if last_purchase_date is not None else None
        )

        # Confidence level
        total_records = len(hist)
        if blended_cycle_days is None:
            data_confidence = "low"
        elif n_usage >= 2 or (initial_cycle_days is not None and n_usage >= 1) or total_records >= 3:
            data_confidence = "high"
        else:
            data_confidence = "medium"

        # 4. Exact 4-state Recommendation Classification
        recommendation: str
        reason: str
        estimated_next_date_str: Optional[str] = None
        days_until_next: Optional[int] = None
        cycle_progress: Optional[float] = None

        if blended_cycle_days is None or last_purchase_date is None:
            recommendation = "needs_confirmation"
            if last_purchase_date is None:
                reason = "尚無購買日期紀錄，消耗資訊不足，請使用者確認上次購買日或設定購買週期。"
            else:
                reason = (
                    f"目前僅有 {total_records} 筆紀錄且尚無消耗完畢日期或初始購買週期，"
                    "消耗資訊不足，請使用者確認實際剩餘量或設定購買週期。"
                )
        else:
            cycle_rounded = max(1.0, round(blended_cycle_days, 1))
            assert days_since_last is not None
            cycle_progress = round(days_since_last / cycle_rounded, 2)
            days_until_next = round(cycle_rounded - days_since_last)
            est_next_date = last_purchase_date + timedelta(days=round(cycle_rounded))
            estimated_next_date_str = est_next_date.isoformat()

            # Stale stock anomaly detection -> 請使用者確認
            recent_activity = False
            activity_threshold_days = cycle_rounded * 1.5
            if last_consumed_date and (ref_today - last_consumed_date).days <= activity_threshold_days:
                recent_activity = True
            if latest_item_update_date and (ref_today - latest_item_update_date).days <= activity_threshold_days:
                recent_activity = True

            if current_stock > 0 and days_since_last > cycle_rounded * 2.5 and not recent_activity:
                recommendation = "needs_confirmation"
                reason = (
                    f"距上次購買已過 {days_since_last} 天（超過預估週期 {cycle_rounded:.0f} 天的 2.5 倍），"
                    f"但系統仍顯示有庫存 {current_stock:g} {unit}，消耗資訊可能未更新，請使用者確認實際庫存。"
                )
            elif (
                (current_stock <= 0 and (cycle_progress >= 0.70 or last_consumed_date is not None and last_consumed_date >= last_purchase_date))
                or days_until_next <= max(2, round(cycle_rounded * 0.15))
                or (current_stock > 0 and urgent_expiring_qty >= current_stock and cycle_progress >= 0.50)
            ):
                recommendation = "recommend_buy"
                if current_stock <= 0:
                    reason = (
                        f"目前庫存已用盡，且距上次購買已達 {days_since_last} 天"
                        f"（預估週期 {cycle_rounded:.0f} 天），建議立即補貨。"
                    )
                elif urgent_expiring_qty >= current_stock:
                    reason = (
                        f"現有庫存 {current_stock:g} {unit}即將於 {urgent_days} 天內全數過期，"
                        f"依購買頻率（約 {cycle_rounded:.0f} 天/次）建議購買替換。"
                    )
                else:
                    due_text = "已到補貨時點" if days_until_next <= 0 else f"約 {days_until_next} 天後到達補貨時點"
                    reason = (
                        f"依初始與使用後頻率分析（約 {cycle_rounded:.0f} 天/次），"
                        f"{due_text}，建議加入本次採買清單。"
                    )
            elif (
                0.60 <= cycle_progress < 0.85
                or (0 < current_stock <= avg_purchase_qty * 0.35 and cycle_progress >= 0.45)
                or (expiring_soon_qty > 0 and current_stock - expiring_soon_qty <= 0)
                or (current_stock <= 0 and cycle_progress < 0.70)
            ):
                recommendation = "recommend_small_buy"
                if expiring_soon_qty > 0 and current_stock - expiring_soon_qty <= 0:
                    reason = (
                        f"現有庫存 {current_stock:g} {unit}即將在 {warn_days} 天內過期，"
                        "為避免斷貨與浪費，建議先少量購買新鮮品項。"
                    )
                elif current_stock <= 0:
                    reason = (
                        f"庫存已用盡但距上次購買僅 {days_since_last} 天（快於歷史週期 {cycle_rounded:.0f} 天），"
                        "建議先少量購買並持續記錄消耗。"
                    )
                else:
                    reason = (
                        f"目前週期進度達 {int(cycle_progress * 100)}%（剩餘庫存 {current_stock:g} {unit}），"
                        f"距離下次建議購買約 {max(days_until_next, 0)} 天，建議少量購買備用。"
                    )
            else:
                recommendation = "no_need_to_buy"
                reason = (
                    f"目前仍有庫存 {current_stock:g} {unit}，且距上次購買僅 {days_since_last} 天"
                    f"（預估週期 {cycle_rounded:.0f} 天，還有約 {max(days_until_next, 0)} 天），暫時不需購買。"
                )

        results.append(
            {
                "item_name": display_name,
                "normalized_name": norm,
                "category": category,
                "recommendation": recommendation,
                "recommendation_label": RECOMMENDATION_LABELS[recommendation],
                "reason": reason,
                "initial_cycle_days": round(initial_cycle_days, 1) if initial_cycle_days is not None else None,
                "usage_cycle_days": round(usage_cycle_days, 1) if usage_cycle_days is not None else None,
                "blended_cycle_days": round(blended_cycle_days, 1) if blended_cycle_days is not None else None,
                "usage_weight": round(usage_weight, 2),
                "current_stock": round(current_stock, 2),
                "unit": unit,
                "avg_purchase_qty": avg_purchase_qty,
                "last_purchase_date": last_purchase_date.isoformat() if last_purchase_date else None,
                "days_since_last_purchase": days_since_last,
                "estimated_next_purchase_date": estimated_next_date_str,
                "days_until_next_purchase": days_until_next,
                "cycle_progress": cycle_progress,
                "total_records": total_records,
                "initial_record_count": len(initial_records),
                "usage_record_count": len(usage_records),
                "expiring_soon_qty": round(expiring_soon_qty, 2),
                "urgent_expiring_qty": round(urgent_expiring_qty, 2),
                "data_confidence": data_confidence,
            }
        )

    results.sort(
        key=lambda x: (
            rec_rank.get(x["recommendation"], 9),
            x["days_until_next_purchase"] if x["days_until_next_purchase"] is not None else 9999,
            x["item_name"],
        )
    )
    return results
