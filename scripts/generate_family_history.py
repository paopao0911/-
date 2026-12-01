"""Generate a realistic 6-month (2026-06-01 to 2026-11-30) Taiwanese 2A2K family shopping history."""

from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "sample_data"

START_DATE = date(2026, 6, 1)
END_DATE = date(2026, 11, 30)
REF_TODAY = date(2026, 12, 1)

HEADERS = [
    "品名",
    "分類",
    "存放位置",
    "數量",
    "單位",
    "購買日期",
    "有效期限",
    "用完日期",
    "備註",
]


def _iso(d: date | None) -> str:
    return d.isoformat() if d is not None else ""


def _generate_recurring_series(
    rng: random.Random,
    name: str,
    category: str,
    location: str,
    qty: float,
    unit: str,
    base_cycle: int,
    shelf_life_days: int | None,
    last_purchase: date,
    last_consumed: date | None,
    last_expiry: date | None,
    note: str,
    jitter: int = 1,
) -> list[dict[str, Any]]:
    """Build backwards from last_purchase to START_DATE so the latest state is deterministic."""
    dates: list[date] = [last_purchase]
    cur = last_purchase
    while True:
        step = max(2, base_cycle + rng.randint(-jitter, jitter))
        prev = cur - timedelta(days=step)
        if prev < START_DATE:
            break
        dates.append(prev)
        cur = prev

    dates.sort()
    rows: list[dict[str, Any]] = []
    for idx, pdate in enumerate(dates):
        is_last = idx == len(dates) - 1
        if is_last:
            cdate = last_consumed
            edate = last_expiry
        else:
            next_pdate = dates[idx + 1]
            # Consumed 0-2 days before next purchase (at least 1 day after purchase)
            gap = (next_pdate - pdate).days
            c_offset = max(1, gap - rng.randint(0, min(2, max(0, gap - 1))))
            cdate = pdate + timedelta(days=c_offset)
            edate = (pdate + timedelta(days=shelf_life_days)) if shelf_life_days else None

        rows.append(
            {
                "品名": name,
                "分類": category,
                "存放位置": location,
                "數量": qty,
                "單位": unit,
                "購買日期": _iso(pdate),
                "有效期限": _iso(edate),
                "用完日期": _iso(cdate),
                "備註": note,
            }
        )
    return rows


def build_dataset(seed: int = 20261201) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    all_rows: list[dict[str, Any]] = []

    # Recurring items covering all 11 categories & 7 storage locations
    # Carefully calibrated around REF_TODAY = 2026-12-01
    recurring_specs = [
        # --- 建議購買 (Recommend Buy) ---
        ("光泉全脂鮮乳 (1857ml)", "乳製品與蛋", "冷藏", 1, "瓶", 5, 10, date(2026, 11, 25), date(2026, 11, 30), date(2026, 12, 4), "小孩早餐必備", 1),
        ("義美無糖豆漿 (1000ml)", "飲品與茶水", "冷藏", 2, "瓶", 7, 12, date(2026, 11, 23), date(2026, 11, 30), date(2026, 12, 5), "大人早餐搭配", 1),
        ("鮮奶厚片吐司", "零食與烘焙", "常溫儲藏", 1, "條", 6, 5, date(2026, 11, 26), None, date(2026, 12, 1), "今日到期且接近補貨週期", 1),
        ("純水兒童濕紙巾 (80抽)", "日用與清潔", "客廳", 3, "包", 14, None, date(2026, 11, 16), None, None, "客廳餐桌常用", 2),
        ("有機嫩豆腐", "生鮮蔬果", "冷藏", 2, "盒", 7, 7, date(2026, 11, 25), None, date(2026, 12, 2), "明日到期，週期將至", 1),

        # --- 建議少量購買 (Recommend Small Buy) ---
        ("洗選紅殼雞蛋 (10入)", "乳製品與蛋", "冷藏", 2, "盒", 8, 14, date(2026, 11, 25), None, date(2026, 12, 7), "剩半盒，週期進度75%", 1),
        ("舒潔抽取式衛生紙 (8包串)", "日用與清潔", "常溫儲藏", 1, "串", 18, None, date(2026, 11, 18), None, None, "快用完可先補一小串", 2),
        ("有機香蕉 (袋)", "生鮮蔬果", "常溫儲藏", 1, "袋", 7, 6, date(2026, 11, 26), None, date(2026, 12, 2), "小孩點心水果", 1),
        ("富士蘋果 (5入)", "生鮮蔬果", "冷藏", 1, "袋", 10, 14, date(2026, 11, 24), None, date(2026, 12, 8), "飯後水果", 1),
        ("冷凍高麗菜豬肉水餃", "冷凍食品", "冷凍", 2, "包", 15, 90, date(2026, 11, 20), None, date(2027, 2, 18), "加班快速晚餐備品", 2),
        ("台灣豬梅花肉片", "肉類與海鮮", "冷凍", 2, "盒", 9, 30, date(2026, 11, 24), None, date(2026, 12, 24), "分裝冷凍保存", 1),

        # --- 暫時不需購買 (No Need to Buy) ---
        ("新鮮草莓 (大盒)", "生鮮蔬果", "冷藏", 1, "盒", 14, 4, date(2026, 11, 26), None, date(2026, 11, 30), "已過期1天！提醒檢查處理", 2),
        ("去骨雞腿排", "肉類與海鮮", "冷藏", 2, "盒", 8, 5, date(2026, 11, 29), None, date(2026, 12, 4), "剛買不久，注意4日到期", 1),
        ("挪威薄鹽鮭魚排", "肉類與海鮮", "冷凍", 4, "片", 21, 60, date(2026, 11, 26), None, date(2027, 1, 25), "冷凍庫存充足", 2),
        ("冷凍花椰菜米", "冷凍食品", "冷凍", 2, "包", 20, 120, date(2026, 11, 25), None, date(2027, 3, 25), "配菜方便", 2),
        ("台梗九號白米 (5kg)", "調味與乾貨", "廚房", 1, "包", 28, 180, date(2026, 11, 24), None, date(2027, 5, 23), "米缸剛補滿", 3),
        ("無糖綠茶 (6入組)", "飲品與茶水", "常溫儲藏", 1, "組", 16, 180, date(2026, 11, 27), None, date(2027, 5, 26), "大人上班帶出門", 2),
        ("蘇打餅乾 (家庭號)", "零食與烘焙", "客廳", 2, "盒", 18, 150, date(2026, 11, 26), None, date(2027, 4, 25), "小朋友課後零食", 2),
        ("抗菌濃縮洗衣精", "日用與清潔", "浴室", 1, "瓶", 42, None, date(2026, 11, 22), None, None, "剛開封補貨", 3),
        ("天然柑橘洗碗精", "日用與清潔", "廚房", 1, "瓶", 35, None, date(2026, 11, 20), None, None, "廚房常備", 3),
        ("溫和植萃沐浴乳", "個人保養與衛浴", "浴室", 1, "瓶", 45, None, date(2026, 11, 18), None, None, "全家共用", 4),
        ("兒童草莓味牙膏", "個人保養與衛浴", "浴室", 2, "條", 50, None, date(2026, 11, 15), None, None, "兩位小朋友共用", 4),
        ("兒童綜合維他命咀嚼錠", "藥品與保健", "藥箱", 1, "瓶", 45, 365, date(2026, 11, 18), None, date(2027, 11, 18), "每日一顆", 3),
        ("3M 驅塵撢替換布", "其他居家物品", "客廳", 1, "包", 55, None, date(2026, 11, 15), None, None, "假日打掃用", 5),
    ]

    for spec in recurring_specs:
        all_rows.extend(_generate_recurring_series(rng, *spec))

    # --- 請使用者確認 (Needs Confirmation) ---
    # 1) Stale stock anomaly: earlier ~25d cycle, last bought 2026-09-10 with no consumed_date
    all_rows.extend(
        _generate_recurring_series(
            rng,
            name="大燕麥片 (罐裝)",
            category="零食與烘焙",
            location="廚房",
            qty=1,
            unit="罐",
            base_cycle=25,
            shelf_life_days=180,
            last_purchase=date(2026, 9, 10),
            last_consumed=None,
            last_expiry=date(2027, 3, 9),
            note="久未更新消耗狀態",
            jitter=2,
        )
    )

    # 2) Single-purchase items with insufficient consumption info (no cycle / no consumed_date)
    single_items = [
        ("特級初榨橄欖油 (750ml)", "調味與乾貨", "廚房", 1, "瓶", date(2026, 8, 18), date(2027, 8, 18), "", "偶爾煎煮使用，消耗速度待確認"),
        ("兒童退熱貼 (16片裝)", "藥品與保健", "藥箱", 1, "盒", date(2026, 9, 25), date(2028, 3, 25), "", "居家備用醫藥品"),
        ("無調味綜合堅果桶", "零食與烘焙", "客廳", 1, "桶", date(2026, 10, 28), date(2027, 2, 25), "", "僅買過一次，尚無消耗紀錄"),
        ("韓國蜂蜜柚子茶", "飲品與茶水", "冷藏", 1, "罐", date(2026, 10, 12), date(2027, 4, 10), "", "天冷偶爾沖泡"),
    ]
    for name, cat, loc, qty, unit, pdate, edate, cdate, note in single_items:
        all_rows.append(
            {
                "品名": name,
                "分類": cat,
                "存放位置": loc,
                "數量": qty,
                "單位": unit,
                "購買日期": _iso(pdate),
                "有效期限": _iso(edate),
                "用完日期": cdate,
                "備註": note,
            }
        )

    # Sort chronologically by purchase date, then category and name
    all_rows.sort(key=lambda r: (r["購買日期"], r["分類"], r["品名"]))
    return all_rows


def write_outputs(rows: list[dict[str, Any]]) -> dict[str, Path]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. CSV (UTF-8-BOM for Windows Excel compatibility)
    csv_path = OUTPUT_DIR / "family_2a2k_6months.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(rows)

    # 2. JSON
    json_path = OUTPUT_DIR / "family_2a2k_6months.json"
    json_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3. Excel (.xlsx)
    xlsx_path = OUTPUT_DIR / "family_2a2k_6months.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "半年家庭購物歷程(2大2小)"
    ws.append(HEADERS)

    header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for r in rows:
        ws.append([r[h] for h in HEADERS])

    ws.freeze_panes = "A2"
    widths = [24, 16, 12, 8, 8, 14, 14, 14, 28]
    for idx, w in enumerate(widths, start=1):
        col_letter = openpyxl.utils.get_column_letter(idx)
        ws.column_dimensions[col_letter].width = w

    wb.save(xlsx_path)

    return {"xlsx": xlsx_path, "csv": csv_path, "json": json_path}


if __name__ == "__main__":
    dataset = build_dataset()
    paths = write_outputs(dataset)
    print(f"Generated {len(dataset)} rows across {len({r['品名'] for r in dataset})} unique items.")
    for k, p in paths.items():
        print(f"  {k}: {p}")
