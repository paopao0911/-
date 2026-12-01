"""Optional demo dataset showcasing expiry reminders and all 4 AI habit recommendations."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from backend.database import normalize_name, now_iso


def load_demo_data(conn: sqlite3.Connection, user_id: int = 1) -> dict[str, int]:
    """Reset and populate realistic Traditional Chinese household + fridge demo data for one user."""
    conn.execute("DELETE FROM items WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM purchase_history WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM alert_states WHERE user_id = ?", (user_id,))

    today = date.today()
    now = now_iso()

    def d(offset: int) -> str:
        return (today + timedelta(days=offset)).isoformat()

    # Active + consumed items across categories
    demo_items = [
        # Urgent / Expired fridge items
        ("鮮乳", "乳製品與蛋", "冷藏", 1, "瓶", d(-13), d(2), "active", 0.96, "開封後請於 3 天內飲用完畢"),
        ("新鮮草莓", "生鮮蔬果", "冷藏", 1, "盒", d(-5), d(-1), "active", 0.94, "已超過最佳賞味期，請檢查是否發霉"),
        ("嫩豆腐", "生鮮蔬果", "冷藏", 2, "盒", d(-4), d(1), "active", 0.92, "明日到期，建議今晚料理"),
        ("雞蛋 (10入)", "乳製品與蛋", "冷藏", 1, "盒", d(-6), d(5), "active", 0.95, "尖端朝下放置可延長保鮮"),
        ("挪威鮭魚排", "肉類與海鮮", "冷凍", 2, "片", d(-10), d(35), "active", 0.91, "冷凍分裝保存"),
        ("冷凍水餃", "冷凍食品", "冷凍", 1, "包", d(-20), d(60), "active", 0.93, "隨時可快速加熱"),
        ("抽取式衛生紙", "日用與清潔", "常溫儲藏", 2, "包", d(-18), None, "active", 0.98, "剩最後 2 包"),
        ("濃縮洗衣精", "日用與清潔", "浴室", 1, "瓶", d(-4), None, "active", 0.97, "剛補貨不久"),
        ("維生素 C 發泡錠", "藥品與保健", "藥箱", 1, "條", d(-15), d(180), "active", 0.90, "注意防潮密封"),
        ("抹茶粉", "飲品與茶水", "廚房", 1, "罐", d(-60), d(90), "active", 0.89, "久未更新消耗狀態"),
        # Consumed item (stock 0)
        ("無糖豆漿", "飲品與茶水", "冷藏", 0, "瓶", d(-8), d(-1), "consumed", 0.95, "已飲用完畢"),
    ]

    for name, cat, loc, qty, unit, pdate, edate, status, conf, notes in demo_items:
        conn.execute(
            """
            INSERT INTO items (
                user_id, name, normalized_name, category, storage_location, quantity, unit,
                purchase_date, expiry_date, status, ai_confidence, ai_notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, name, normalize_name(name), cat, loc, qty, unit, pdate, edate, status, conf, notes, now, now),
        )

    # Purchase history showing initial baseline + post-usage updates across ALL 4 recommendations
    demo_history = [
        # 1. 無糖豆漿 -> 建議購買 (consumed, cycle ~7 days, 8 days since last purchase)
        ("無糖豆漿", "飲品與茶水", 1, "瓶", d(-29), d(-22), "initial", 7, "初始常購設定"),
        ("無糖豆漿", "飲品與茶水", 1, "瓶", d(-22), d(-15), "usage", None, "使用後購買"),
        ("無糖豆漿", "飲品與茶水", 1, "瓶", d(-15), d(-8), "usage", None, "使用後購買"),
        ("無糖豆漿", "飲品與茶水", 1, "瓶", d(-8), d(-1), "usage", None, "已喝完"),
        # 2. 鮮乳 -> 建議購買 (urgent expiring + near cycle end)
        ("鮮乳", "乳製品與蛋", 1, "瓶", d(-40), d(-27), "initial", 14, "初始兩週買一次"),
        ("鮮乳", "乳製品與蛋", 1, "瓶", d(-27), d(-14), "usage", None, "使用後補貨"),
        ("鮮乳", "乳製品與蛋", 1, "瓶", d(-13), None, "usage", None, "快到期且週期將至"),
        # 3. 抽取式衛生紙 -> 建議少量購買 (cycle ~24 days, 18 days elapsed -> 75% progress)
        ("抽取式衛生紙", "日用與清潔", 6, "包", d(-72), d(-45), "initial", 26, "初始週期"),
        ("抽取式衛生紙", "日用與清潔", 6, "包", d(-42), d(-19), "usage", None, "實際消耗較快"),
        ("抽取式衛生紙", "日用與清潔", 4, "包", d(-18), None, "usage", None, "目前剩2包"),
        # 4. 雞蛋 (10入) -> 建議少量購買 (cycle ~10 days, 6 days elapsed -> 60% progress, expiring in 5 days)
        ("雞蛋 (10入)", "乳製品與蛋", 1, "盒", d(-26), d(-16), "initial", 10, "固定每10天買一盒"),
        ("雞蛋 (10入)", "乳製品與蛋", 1, "盒", d(-16), d(-6), "usage", None, "使用後補貨"),
        ("雞蛋 (10入)", "乳製品與蛋", 1, "盒", d(-6), None, "usage", None, "冰箱內尚有半盒"),
        # 5. 濃縮洗衣精 -> 暫時不需購買 (cycle ~45 days, 4 days elapsed)
        ("濃縮洗衣精", "日用與清潔", 1, "瓶", d(-94), d(-49), "initial", 45, "初始週期"),
        ("濃縮洗衣精", "日用與清潔", 1, "瓶", d(-49), d(-5), "usage", None, "用完再買"),
        ("濃縮洗衣精", "日用與清潔", 1, "瓶", d(-4), None, "usage", None, "剛補貨"),
        # 6. 冷凍水餃 -> 暫時不需購買 (cycle ~60 days, 20 days elapsed)
        ("冷凍水餃", "冷凍食品", 2, "包", d(-80), None, "initial", 60, "大包裝常備"),
        ("冷凍水餃", "冷凍食品", 1, "包", d(-20), None, "usage", None, "庫存充足"),
        # 7. 橄欖油 -> 請使用者確認 (only 1 record, no cycle, no consumed_date)
        ("特級初榨橄欖油", "調味與乾貨", 1, "瓶", d(-30), None, "initial", None, "尚未設定消耗週期"),
        # 8. 抹茶粉 -> 請使用者確認 (stale stock anomaly: cycle 20d, 60d elapsed, still shows stock 1)
        ("抹茶粉", "飲品與茶水", 1, "罐", d(-80), d(-61), "initial", 20, "初始設定每20天補貨"),
        ("抹茶粉", "飲品與茶水", 1, "罐", d(-60), None, "usage", None, "久未記錄消耗"),
    ]

    for name, cat, qty, unit, pdate, cdate, source, exp_cycle, notes in demo_history:
        conn.execute(
            """
            INSERT INTO purchase_history (
                user_id, item_name, normalized_name, category, quantity, unit,
                purchase_date, consumed_date, source, explicit_cycle_days, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, name, normalize_name(name), cat, qty, unit, pdate, cdate, source, exp_cycle, notes, now),
        )

    # Make sure 特級初榨橄欖油 has an active item too
    conn.execute(
        """
        INSERT INTO items (
            user_id, name, normalized_name, category, storage_location, quantity, unit,
            purchase_date, expiry_date, status, ai_notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
        """,
        (user_id, "特級初榨橄欖油", normalize_name("特級初榨橄欖油"), "調味與乾貨", "廚房", 1, "瓶", d(-30), d(240), "避光存放", now, now),
    )

    return {
        "items_count": len(demo_items) + 1,
        "history_count": len(demo_history),
    }
