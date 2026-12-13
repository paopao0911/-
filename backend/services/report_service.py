"""Plain-language monthly consumer tendency analysis and friendly email renderers."""

from __future__ import annotations

import html
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any, Optional

from backend.services import ai_service, expiry_service, habit_engine
from backend.services.expiry_service import parse_iso_date


def _pick_persona(
    total_purchases: int,
    top_cat: str,
    avg_gap_days: Optional[float],
    cat_shares: dict[str, float],
) -> tuple[str, str]:
    if total_purchases < 3:
        return "🌱", "剛開始整理家裡的新手"

    fresh_share = (
        cat_shares.get("生鮮蔬果", 0.0)
        + cat_shares.get("乳製品與蛋", 0.0)
        + cat_shares.get("肉類與海鮮", 0.0)
    )
    household_share = cat_shares.get("日用與清潔", 0.0) + cat_shares.get("個人保養與衛浴", 0.0)
    treat_share = cat_shares.get("零食與烘焙", 0.0) + cat_shares.get("飲品與茶水", 0.0)
    frozen_share = cat_shares.get("冷凍食品", 0.0)

    if fresh_share >= 0.48:
        return "🥬", "注重三餐的新鮮料理派"
    if treat_share >= 0.36:
        return "🍪", "懂享受的零食飲品控"
    if household_share >= 0.36:
        return "🧻", "精打細算的居家補貨達人"
    if frozen_share >= 0.28:
        return "❄️", "講求效率的冷凍備餐高手"
    if avg_gap_days is not None and avg_gap_days <= 4.5:
        return "🧺", "常逛超商超市的少量多次派"
    if top_cat in ("調味與乾貨",):
        return "🍳", "熱愛下廚的家庭煮夫／煮婦"
    return "🏠", "採買均衡的生活小管家"


def build_monthly_consumer_report(
    conn: Any,
    user_id: int,
    days: int = 30,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Summarize what a general household bought over the last 30 days in plain everyday language."""
    ref_today = today or date.today()
    cutoff = ref_today - timedelta(days=days)

    history_rows = conn.execute(
        "SELECT * FROM purchase_history WHERE user_id = ? ORDER BY purchase_date DESC, id DESC",
        (user_id,),
    ).fetchall()
    history_dicts = [dict(r) for r in history_rows]

    recent_rows: list[dict[str, Any]] = []
    for r in history_dicts:
        pdate = parse_iso_date(r.get("purchase_date"))
        if pdate and pdate >= cutoff:
            recent_rows.append(r)

    if len(recent_rows) >= 3:
        target_rows = recent_rows
        period_label = f"最近 {days} 天"
    elif history_dicts:
        target_rows = history_dicts
        period_label = "目前累積的紀錄"
    else:
        target_rows = []
        period_label = f"最近 {days} 天"

    all_items = [
        dict(r)
        for r in conn.execute("SELECT * FROM items WHERE user_id = ?", (user_id,)).fetchall()
    ]
    active_items = [it for it in all_items if it.get("status") == "active"]
    discarded_count = sum(1 for it in all_items if it.get("status") == "discarded")

    expiry_data = expiry_service.get_expiry_reminders(conn, user_id=user_id, today=ref_today)
    expired_count = expiry_data["counts"].get("expired", 0)
    urgent_count = expiry_data["counts"].get("urgent", 0)
    warning_count = expiry_data["counts"].get("warning", 0)

    habits = habit_engine.analyze_habits(conn, user_id=user_id, today=ref_today)
    cycle_by_norm = {
        h["normalized_name"]: h.get("blended_cycle_days")
        for h in habits
        if h.get("blended_cycle_days")
    }

    total_purchases = len(target_rows)
    cat_counts: Counter[str] = Counter()
    item_counts: Counter[str] = Counter()
    item_meta: dict[str, dict[str, Any]] = {}
    shopping_dates: set[date] = set()
    weekend_trips = 0
    weekday_trips = 0

    for r in target_rows:
        cat = (r.get("category") or "其他居家物品").strip() or "其他居家物品"
        cat_counts[cat] += 1
        norm = r.get("normalized_name") or (r.get("item_name") or "").lower()
        item_counts[norm] += 1
        if norm not in item_meta:
            item_meta[norm] = {
                "item_name": r.get("item_name") or norm,
                "category": cat,
                "unit": r.get("unit") or "個",
            }
        pdate = parse_iso_date(r.get("purchase_date"))
        if pdate:
            shopping_dates.add(pdate)

    for d in shopping_dates:
        if d.weekday() >= 5:
            weekend_trips += 1
        else:
            weekday_trips += 1

    sorted_dates = sorted(shopping_dates)
    avg_gap_days: Optional[float] = None
    if len(sorted_dates) >= 2:
        gaps = [
            (sorted_dates[i] - sorted_dates[i - 1]).days
            for i in range(1, len(sorted_dates))
            if (sorted_dates[i] - sorted_dates[i - 1]).days > 0
        ]
        if gaps:
            avg_gap_days = round(sum(gaps) / len(gaps), 1)

    cat_shares = {
        cat: (cnt / total_purchases if total_purchases > 0 else 0.0)
        for cat, cnt in cat_counts.items()
    }
    top_cat = cat_counts.most_common(1)[0][0] if cat_counts else ""
    persona_badge, persona_title = _pick_persona(total_purchases, top_cat, avg_gap_days, cat_shares)

    top_categories = [
        {
            "category": cat,
            "count": cnt,
            "percent": round((cnt / total_purchases) * 100) if total_purchases else 0,
        }
        for cat, cnt in cat_counts.most_common(4)
    ]

    top_repeat_items = []
    for norm, cnt in item_counts.most_common(5):
        meta = item_meta[norm]
        top_repeat_items.append(
            {
                "item_name": meta["item_name"],
                "category": meta["category"],
                "buy_count": cnt,
                "cycle_days": cycle_by_norm.get(norm),
            }
        )

    # Shopping rhythm plain Chinese description
    if total_purchases == 0:
        shopping_rhythm = "這個月還沒有購買紀錄，拍張發票或記一筆後，系統就會慢慢摸熟你的採買節奏囉！"
    elif len(shopping_dates) <= 1:
        shopping_rhythm = f"{period_label}共記了 {total_purchases} 樣東西，還在幫你認識平常幾天補一次貨。"
    else:
        rhythm_style = "「少量多次」順手補貨" if (avg_gap_days or 99) <= 5 else "「幾天一次」集中大採購"
        day_pref = ""
        if weekend_trips > weekday_trips:
            day_pref = "，而且比較常在假日／週末逛賣場"
        elif weekday_trips > weekend_trips * 1.5:
            day_pref = "，平常日下班順路買的次數比較多"
        gap_txt = f"大約每 {avg_gap_days} 天會買一次東西" if avg_gap_days else f"共買了 {len(shopping_dates)} 趟"
        shopping_rhythm = f"你偏向{rhythm_style}，{gap_txt}{day_pref}。"

    # Waste check plain Chinese description
    total_waste_alerts = expired_count + discarded_count
    if total_waste_alerts == 0 and urgent_count == 0:
        waste_check = "這陣子庫存顧得很好！家裡沒有放到過期或浪費丟掉的東西，繼續保持！"
    elif expired_count == 0 and discarded_count == 0:
        waste_check = f"目前沒有過期品，但有 {urgent_count} 樣東西這兩天快到期了，這幾天記得優先吃掉喔！"
    else:
        waste_check = (
            f"近期共有 {expired_count} 樣已過期、{discarded_count} 樣曾放到壞掉丟棄，"
            + (f"另外有 {urgent_count} 樣即將到期。" if urgent_count else "建議生鮮一次買剛好夠吃 3～5 天的份量最省荷包！")
        )

    # Headline
    if total_purchases == 0:
        headline = "還沒有這個月的購物紀錄，從今天拍第一張發票開始，下個月就會看到專屬你的採買小報告。"
    else:
        top_names = "、".join(x["item_name"] for x in top_repeat_items[:3])
        cat_txt = f"「{top_categories[0]['category']}」佔了 {top_categories[0]['percent']}%" if top_categories else ""
        headline = (
            f"這段時間你一共添購了 {total_purchases} 次東西，買最多的類別是{cat_txt}；"
            f"家裡最常回購的是「{top_names}」。"
        )

    # Practical everyday tips (up to 3)
    tips: list[str] = []
    if top_categories and top_categories[0]["category"] in ("生鮮蔬果", "乳製品與蛋", "肉類與海鮮"):
        tips.append("你家吃生鮮和鮮奶的速度蠻固定，下次特價時可以挑效期長一點的那盒，比較不怕放到過期。")
    if expired_count > 0 or urgent_count > 0:
        tips.append("家裡還有東西快過期了，這週買菜前可以先看一眼「家裡有什麼」，把快到期的先煮掉最省錢。")
    buy_now_names = [h["item_name"] for h in habits if h["recommendation"] == "recommend_buy"][:3]
    if buy_now_names:
        tips.append(f"目前快補貨清單裡有「{'、'.join(buy_now_names)}」，出門前點開清單對一下才不會漏買。")
    confirm_cnt = sum(1 for h in habits if h["recommendation"] == "needs_confirmation")
    if confirm_cnt > 0:
        tips.append(f"還有 {confirm_cnt} 樣東西不確定家裡剩多少，有空點一下確認，之後抓採買時間會更準！")
    if len(tips) < 3:
        tips.append("買東西後順手拍張發票，不用一分鐘就能把新買的品項跟過期日通通記下來。")

    return {
        "generated_date": ref_today.isoformat(),
        "month_label": f"{ref_today.year} 年 {ref_today.month} 月",
        "period_label": period_label,
        "persona_badge": persona_badge,
        "persona_title": persona_title,
        "headline": headline,
        "ai_note": None,
        "stats": {
            "total_purchases": total_purchases,
            "unique_items_count": len(item_counts),
            "shopping_trips": len(shopping_dates),
            "avg_gap_days": avg_gap_days,
            "active_stock_count": len(active_items),
            "expired_count": expired_count,
            "urgent_count": urgent_count,
            "warning_count": warning_count,
            "discarded_count": discarded_count,
        },
        "top_categories": top_categories,
        "top_repeat_items": top_repeat_items,
        "shopping_rhythm": shopping_rhythm,
        "waste_check": waste_check,
        "tips": tips[:3],
    }


async def enrich_report_with_ai_summary(report: dict[str, Any]) -> dict[str, Any]:
    """Optionally add a warm 1-paragraph friend-like summary from background Gemini/Ollama AI."""
    if report["stats"]["total_purchases"] == 0:
        return report

    cloud = ai_service._env_cloud_config()
    if not cloud:
        return report

    cats_txt = "、".join(f"{c['category']}({c['percent']}%)" for c in report["top_categories"])
    items_txt = "、".join(f"{i['item_name']}買了{i['buy_count']}次" for i in report["top_repeat_items"])
    prompt = (
        "你是親切的居家生活小管家「智庫管家」。請用非常白話、像朋友聊天的繁體中文，"
        "針對這位一般家庭使用者的消費資料寫一段 90～130 字的『本月消費傾向小總結與貼心建議』"
        "（絕對不要出現任何工程詞、演算法、權重、統計名詞）：\n"
        f"- 採買風格：{report['persona_title']}\n"
        f"- {report['period_label']}共記 {report['stats']['total_purchases']} 筆、{report['stats']['shopping_trips']} 趟\n"
        f"- 最常買類別：{cats_txt or '尚無'}\n"
        f"- 最常回購：{items_txt or '尚無'}\n"
        f"- 採買節奏：{report['shopping_rhythm']}\n"
        f"- 過期防浪費檢查：{report['waste_check']}"
    )

    try:
        if cloud["provider"] == "openai":
            txt = await ai_service._call_openai(
                api_key=cloud["api_key"],
                model=cloud["model"],
                base_url=cloud["base_url"],
                prompt=prompt,
                expect_json=False,
            )
        else:
            txt = await ai_service._call_gemini(
                api_key=cloud["api_key"],
                model=cloud["model"],
                prompt=prompt,
                expect_json=False,
            )
        cleaned = (txt or "").strip()
        if cleaned:
            report["ai_note"] = cleaned
    except Exception:
        pass
    return report


def render_daily_reminder_email(
    display_name: str,
    expiry_alerts: list[dict[str, Any]],
    habit_alerts: list[dict[str, Any]],
    app_url: str = "",
) -> tuple[str, str, str]:
    """Format a friendly daily expiry & restock reminder email as (subject, text, html)."""
    buy_alerts = [h for h in habit_alerts if h.get("recommendation") in ("recommend_buy", "recommend_small_buy")]
    subject = f"【智庫管家】家裡有 {len(expiry_alerts)} 樣快過期、{len(buy_alerts)} 樣該補貨囉"

    lines = [f"{display_name} 你好！智庫管家幫你檢查過今天的冰箱與日用品囉：\n"]
    if expiry_alerts:
        lines.append("⏰ 【要趕快吃掉或處理】")
        for a in expiry_alerts[:10]:
            lines.append(f"- {a['name']}（{a['expiry_label']}，放在{a['storage_location']}，剩 {a['quantity']} {a['unit']}）")
        lines.append("")
    if buy_alerts:
        lines.append("🛒 【最近該補貨的東西】")
        for h in buy_alerts[:10]:
            lines.append(f"- {h['item_name']}（{h['recommendation_label']}）：{h['reason']}")
        lines.append("")
    if not expiry_alerts and not buy_alerts:
        lines.append("太棒了！今天家裡沒有快過期或急著要買的東西。")
    if app_url:
        lines.append(f"\n👉 點這裡打開智庫管家：{app_url}")
    text_body = "\n".join(lines)

    exp_html = "".join(
        f"<li style='margin:6px 0;'><strong>{html.escape(str(a['name']))}</strong>"
        f" — <span style='color:#dc2626;font-weight:700;'>{html.escape(str(a['expiry_label']))}</span>"
        f"（放在{html.escape(str(a['storage_location']))}，剩 {a['quantity']} {html.escape(str(a['unit']))}）</li>"
        for a in expiry_alerts[:10]
    )
    buy_html = "".join(
        f"<li style='margin:6px 0;'><strong>{html.escape(str(h['item_name']))}</strong>"
        f" <span style='background:#fef3c7;color:#92400e;padding:2px 8px;border-radius:999px;font-size:12px;'>"
        f"{html.escape(str(h['recommendation_label']))}</span><br/>"
        f"<span style='color:#64748b;font-size:13px;'>{html.escape(str(h['reason']))}</span></li>"
        for h in buy_alerts[:10]
    )

    sections = []
    if exp_html:
        sections.append(f"<h3 style='margin:16px 0 8px;color:#0f766e;'>⏰ 要趕快吃掉或處理</h3><ul style='padding-left:18px;margin:0;'>{exp_html}</ul>")
    if buy_html:
        sections.append(f"<h3 style='margin:16px 0 8px;color:#0f766e;'>🛒 最近該買什麼</h3><ul style='padding-left:18px;margin:0;'>{buy_html}</ul>")
    if not sections:
        sections.append("<p style='color:#059669;'>太棒了！今天家裡沒有快過期或急著補貨的品項。</p>")

    btn_html = (
        f"<div style='margin-top:20px;'><a href='{html.escape(app_url)}' "
        "style='display:inline-block;background:#0f766e;color:#fff;text-decoration:none;padding:10px 18px;border-radius:10px;font-weight:700;'>"
        "打開智庫管家看看</a></div>"
        if app_url
        else ""
    )

    html_body = (
        "<div style='font-family:PingFang TC,Microsoft JhengHei,sans-serif;max-width:560px;margin:0 auto;padding:20px;background:#faf8f5;color:#1e293b;'>"
        "<div style='background:#ffffff;border:1px solid #e8e1d7;border-radius:16px;padding:22px;'>"
        "<div style='font-size:18px;font-weight:800;color:#0f766e;'>智庫管家 · 今日貼心提醒</div>"
        f"<p style='color:#475569;'>{html.escape(display_name)} 你好，幫你整理好今天的冰箱與日用品狀況：</p>"
        f"{''.join(sections)}{btn_html}"
        "<p style='margin-top:18px;font-size:12px;color:#94a3b8;'>想調整提醒時間或關閉 Gmail 通知，可隨時到網頁右上角「提醒設定」更改。</p>"
        "</div></div>"
    )
    return subject, text_body, html_body


def render_monthly_report_email(
    display_name: str,
    report: dict[str, Any],
    app_url: str = "",
) -> tuple[str, str, str]:
    """Format the plain-language monthly consumer tendency report as (subject, text, html)."""
    subject = f"【智庫管家】{display_name} 的 {report['month_label']} 居家消費傾向月報"

    summary_text = report.get("ai_note") or report["headline"]
    lines = [
        f"{display_name} 你好！這是你的 {report['month_label']} 消費傾向小報告：\n",
        f"🏷️ 採買類型：{report['persona_badge']} {report['persona_title']}",
        summary_text,
        "",
        f"📦 最常買分類：" + ("、".join(f"{c['category']}({c['percent']}%)" for c in report["top_categories"]) or "尚無紀錄"),
        f"🔁 最常回購：" + ("、".join(f"{i['item_name']}({i['buy_count']}次)" for i in report["top_repeat_items"]) or "尚無紀錄"),
        f"🕒 採買節奏：{report['shopping_rhythm']}",
        f"🗑️ 防浪費體檢：{report['waste_check']}",
        "",
        "💡 下個月省錢小建議：",
    ]
    for tip in report["tips"]:
        lines.append(f"- {tip}")
    if app_url:
        lines.append(f"\n👉 打開智庫管家：{app_url}")
    text_body = "\n".join(lines)

    cat_rows_html = "".join(
        f"<div style='margin:6px 0;font-size:14px;'>"
        f"<div style='display:flex;justify-content:space-between;'><span>{html.escape(c['category'])}</span><strong>{c['percent']}%（{c['count']} 次）</strong></div>"
        f"<div style='height:8px;background:#ece7df;border-radius:999px;overflow:hidden;margin-top:3px;'>"
        f"<div style='height:100%;width:{c['percent']}%;background:#0f766e;'></div></div></div>"
        for c in report["top_categories"]
    ) or "<p style='color:#64748b;font-size:13px;'>累積幾筆購買紀錄後就會出現分類比例囉。</p>"

    repeat_html = "".join(
        f"<span style='display:inline-block;background:#f0fdfa;border:1px solid #99f6e4;color:#0f766e;padding:4px 10px;border-radius:999px;font-size:13px;margin:3px 4px 3px 0;'>"
        f"{html.escape(i['item_name'])} · {i['buy_count']}次</span>"
        for i in report["top_repeat_items"]
    ) or "<span style='color:#64748b;font-size:13px;'>尚無資料</span>"

    tips_html = "".join(f"<li style='margin:5px 0;'>{html.escape(t)}</li>" for t in report["tips"])
    btn_html = (
        f"<div style='margin-top:18px;'><a href='{html.escape(app_url)}' "
        "style='display:inline-block;background:#0f766e;color:#fff;text-decoration:none;padding:10px 18px;border-radius:10px;font-weight:700;'>"
        "進智庫管家看完整明細</a></div>"
        if app_url
        else ""
    )

    html_body = (
        "<div style='font-family:PingFang TC,Microsoft JhengHei,sans-serif;max-width:580px;margin:0 auto;padding:20px;background:#faf8f5;color:#1e293b;'>"
        "<div style='background:#ffffff;border:1px solid #e8e1d7;border-radius:18px;padding:24px;'>"
        f"<div style='font-size:13px;color:#0f766e;font-weight:700;'>智庫管家 · {html.escape(report['month_label'])} 居家月報</div>"
        f"<h2 style='margin:6px 0 10px;font-size:21px;'>{html.escape(report['persona_badge'])} 你的採買風格：{html.escape(report['persona_title'])}</h2>"
        f"<p style='background:#f0fdfa;padding:12px 14px;border-radius:12px;color:#134e4a;line-height:1.6;'>{html.escape(summary_text)}</p>"
        "<h3 style='margin:16px 0 6px;font-size:15px;'>📦 這陣子最常買的類別</h3>"
        f"{cat_rows_html}"
        "<h3 style='margin:16px 0 6px;font-size:15px;'>🔁 最常回購的好物</h3>"
        f"<div>{repeat_html}</div>"
        "<h3 style='margin:16px 0 6px;font-size:15px;'>🕒 採買節奏與小體檢</h3>"
        f"<p style='margin:4px 0;font-size:14px;color:#334155;'>{html.escape(report['shopping_rhythm'])}</p>"
        f"<p style='margin:4px 0;font-size:14px;color:#334155;'>{html.escape(report['waste_check'])}</p>"
        "<h3 style='margin:16px 0 6px;font-size:15px;'>💡 下個月的省錢小建議</h3>"
        f"<ul style='padding-left:18px;margin:0;font-size:14px;color:#334155;'>{tips_html}</ul>"
        f"{btn_html}"
        "<p style='margin-top:18px;font-size:12px;color:#94a3b8;'>想調整寄送日期或關閉每月月報，可隨時到網頁「提醒設定」更改。</p>"
        "</div></div>"
    )
    return subject, text_body, html_body
