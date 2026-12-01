"""CSV, JSON, and Excel (.xlsx) import/export service with column mapping & templates."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import time
import uuid
from datetime import date, datetime
from typing import Any, Optional

import openpyxl

from backend.database import normalize_name, now_iso
from backend.models import CATEGORIES, STORAGE_LOCATIONS

# In-memory TTL preview cache (token -> {created_at, rows, headers})
_PREVIEW_CACHE: dict[str, dict[str, Any]] = {}
_PREVIEW_TTL_SECONDS = 1800

TARGET_FIELD_ALIASES: dict[str, list[str]] = {
    "name": ["品名", "物品", "名稱", "商品名稱", "物品名稱", "item", "item_name", "name", "product", "title"],
    "category": ["分類", "類別", "品類", "category", "type", "group"],
    "purchase_date": ["購買日期", "購入日期", "日期", "買入日期", "purchase_date", "date", "bought_at", "buy_date"],
    "quantity": ["數量", "購買數量", "庫存", "qty", "quantity", "count", "amount"],
    "unit": ["單位", "unit"],
    "expiry_date": ["有效期限", "到期日", "效期", "保存期限", "expiry_date", "expiry", "best_before", "exp_date"],
    "explicit_cycle_days": [
        "購買週期",
        "平均週期",
        "週期",
        "頻率",
        "平均購買週期",
        "平均購買週期(天)",
        "週期(天)",
        "cycle",
        "cycle_days",
        "frequency",
        "frequency_days",
    ],
    "consumed_date": ["用完日期", "消耗日期", "用罄日期", "consumed_date", "finished_date"],
    "storage_location": ["存放位置", "位置", "儲放位置", "location", "storage_location", "storage"],
    "notes": ["備註", "說明", "notes", "memo", "remark"],
}


def _prune_cache() -> None:
    now = time.time()
    expired = [k for k, v in _PREVIEW_CACHE.items() if now - v["created_at"] > _PREVIEW_TTL_SECONDS]
    for k in expired:
        _PREVIEW_CACHE.pop(k, None)


def _decode_text_bytes(content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp950", "big5", "gbk"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _cell_to_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    return str(val).strip()


def normalize_flexible_date(val: Any) -> Optional[str]:
    """Normalize common date formats (YYYY-MM-DD, YYYY/M/D, ROC 115/11/30) to YYYY-MM-DD."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()

    text = str(val).strip()
    if not text:
        return None

    # Handle ISO datetime strings
    if re.match(r"^\d{4}-\d{2}-\d{2}T", text):
        return text[:10]

    # Replace . and / with -
    cleaned = text.replace("/", "-").replace(".", "-")
    # Check YYYY-M-D
    m = re.match(r"^(\d{3,4})-(\d{1,2})-(\d{1,2})(?:\s.*)?$", cleaned)
    if m:
        year = int(m.group(1))
        month = int(m.group(2))
        day = int(m.group(3))
        if year < 1911:  # ROC year support e.g. 115-11-30
            year += 1911
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None

    # Check YYYYMMDD
    m2 = re.match(r"^(\d{4})(\d{2})(\d{2})$", cleaned)
    if m2:
        try:
            return date(int(m2.group(1)), int(m2.group(2)), int(m2.group(3))).isoformat()
        except ValueError:
            return None

    return None


def guess_column_mapping(headers: list[str]) -> dict[str, str]:
    """Suggest mapping from target semantic fields to uploaded file column names."""
    mapping: dict[str, str] = {}
    normalized_headers = {h: h.strip().lower().replace(" ", "_") for h in headers}

    for field, aliases in TARGET_FIELD_ALIASES.items():
        alias_lowers = [a.lower().replace(" ", "_") for a in aliases]
        matched = ""
        # Exact match first
        for orig_h, norm_h in normalized_headers.items():
            if norm_h in alias_lowers or orig_h.strip().lower() in [a.lower() for a in aliases]:
                matched = orig_h
                break
        # Partial substring match fallback
        if not matched:
            for orig_h, norm_h in normalized_headers.items():
                if any(a in norm_h for a in alias_lowers):
                    matched = orig_h
                    break
        mapping[field] = matched
    return mapping


def parse_uploaded_file(filename: str, content: bytes, user_id: int = 1) -> dict[str, Any]:
    """Parse CSV, JSON, or Excel (.xlsx) upload and store preview payload."""
    _prune_cache()
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    rows: list[dict[str, str]] = []
    headers: list[str] = []

    if ext == "csv":
        text = _decode_text_bytes(content)
        reader = csv.DictReader(io.StringIO(text))
        headers = [h.strip() for h in (reader.fieldnames or []) if h and h.strip()]
        for raw in reader:
            row = {k.strip(): (v.strip() if v is not None else "") for k, v in raw.items() if k and k.strip()}
            if any(row.values()):
                rows.append(row)
    elif ext == "json":
        text = _decode_text_bytes(content)
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            for candidate_key in ("items", "records", "data", "history", "rows"):
                if isinstance(parsed.get(candidate_key), list):
                    parsed = parsed[candidate_key]
                    break
        if not isinstance(parsed, list):
            raise ValueError("JSON 檔案必須為陣列格式，或包含 items / records / data 陣列。")
        seen_headers: list[str] = []
        for obj in parsed:
            if not isinstance(obj, dict):
                continue
            row: dict[str, str] = {}
            for k, v in obj.items():
                ks = str(k).strip()
                if ks not in seen_headers:
                    seen_headers.append(ks)
                row[ks] = _cell_to_str(v)
            if any(row.values()):
                rows.append(row)
        headers = seen_headers
    elif ext in ("xlsx", "xlsm"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        sheet = None
        for sname in wb.sheetnames:
            ws = wb[sname]
            if ws.max_row and ws.max_row >= 1:
                sheet = ws
                break
        if sheet is None:
            raise ValueError("Excel 檔案中找不到有效的資料工作表。")

        all_rows = list(sheet.iter_rows(values_only=True))
        if not all_rows:
            raise ValueError("Excel 工作表為空。")

        raw_headers = [_cell_to_str(c) for c in all_rows[0]]
        headers = [h if h else f"Column_{idx + 1}" for idx, h in enumerate(raw_headers)]
        for rvals in all_rows[1:]:
            row = {}
            for idx, h in enumerate(headers):
                val = rvals[idx] if idx < len(rvals) else None
                row[h] = _cell_to_str(val)
            if any(row.values()):
                rows.append(row)
    else:
        raise ValueError("目前僅支援 .csv、.json 與 .xlsx 檔案格式。")

    if not headers or not rows:
        raise ValueError("檔案中沒有可匯入的資料列。")

    token = uuid.uuid4().hex
    _PREVIEW_CACHE[token] = {
        "created_at": time.time(),
        "user_id": user_id,
        "headers": headers,
        "rows": rows,
        "filename": filename,
    }

    return {
        "preview_token": token,
        "filename": filename,
        "headers": headers,
        "total_rows": len(rows),
        "sample_rows": rows[:5],
        "suggested_mapping": guess_column_mapping(headers),
    }


def _infer_default_location(category: str) -> str:
    mapping = {
        "生鮮蔬果": "冷藏",
        "乳製品與蛋": "冷藏",
        "肉類與海鮮": "冷藏",
        "冷凍食品": "冷凍",
        "飲品與茶水": "冷藏",
        "調味與乾貨": "廚房",
        "零食與烘焙": "常溫儲藏",
        "日用與清潔": "常溫儲藏",
        "個人保養與衛浴": "浴室",
        "藥品與保健": "藥箱",
        "其他居家物品": "常溫儲藏",
    }
    return mapping.get(category, "常溫儲藏")


def commit_import(
    conn: sqlite3.Connection,
    preview_token: str,
    mapping: dict[str, str],
    source: str = "initial",
    sync_to_inventory: bool = True,
    inline_records: Optional[list[dict[str, Any]]] = None,
    user_id: int = 1,
) -> dict[str, Any]:
    """Persist mapped rows into purchase_history and optionally sync active inventory for a user."""
    _prune_cache()
    if inline_records is not None:
        rows = inline_records
    else:
        cached = _PREVIEW_CACHE.get(preview_token)
        if not cached or cached.get("user_id") != user_id:
            raise ValueError("匯入預覽已過期或不存在，請重新上傳檔案。")
        rows = cached["rows"]

    name_col = mapping.get("name", "")
    if not name_col:
        raise ValueError("請指定「品名」對應欄位。")

    today_str = date.today().isoformat()
    now = now_iso()
    imported_history_count = 0
    skipped_count = 0
    warnings: list[str] = []

    latest_per_item: dict[str, dict[str, Any]] = {}

    for idx, row in enumerate(rows, start=1):
        raw_name = str(row.get(name_col) or "").strip()
        if not raw_name:
            skipped_count += 1
            warnings.append(f"第 {idx} 列缺少品名，已略過。")
            continue

        norm = normalize_name(raw_name)
        raw_cat = str(row.get(mapping.get("category", ""), "") or "").strip()
        category = raw_cat if raw_cat in CATEGORIES else "其他居家物品"

        raw_qty = str(row.get(mapping.get("quantity", ""), "") or "").strip()
        try:
            quantity = float(raw_qty) if raw_qty else 1.0
            if quantity < 0:
                quantity = 1.0
        except ValueError:
            quantity = 1.0

        unit = str(row.get(mapping.get("unit", ""), "") or "").strip()[:20] or "個"

        raw_pdate = row.get(mapping.get("purchase_date", ""), "")
        purchase_date = normalize_flexible_date(raw_pdate)
        if not purchase_date:
            purchase_date = today_str
            if str(raw_pdate or "").strip():
                warnings.append(f"第 {idx} 列購買日期「{raw_pdate}」格式無法識別，已改用今日 {today_str}。")

        raw_cdate = row.get(mapping.get("consumed_date", ""), "")
        consumed_date = normalize_flexible_date(raw_cdate)

        raw_exp = row.get(mapping.get("expiry_date", ""), "")
        expiry_date = normalize_flexible_date(raw_exp)

        raw_cycle = str(row.get(mapping.get("explicit_cycle_days", ""), "") or "").strip()
        explicit_cycle: Optional[float] = None
        if raw_cycle:
            try:
                val = float(raw_cycle)
                if val > 0:
                    explicit_cycle = val
            except ValueError:
                warnings.append(f"第 {idx} 列購買週期「{raw_cycle}」非有效數字，已忽略。")

        raw_loc = str(row.get(mapping.get("storage_location", ""), "") or "").strip()
        storage_location = raw_loc if raw_loc in STORAGE_LOCATIONS else _infer_default_location(category)
        notes = str(row.get(mapping.get("notes", ""), "") or "").strip() or None

        conn.execute(
            """
            INSERT INTO purchase_history (
                user_id, item_name, normalized_name, category, quantity, unit,
                purchase_date, consumed_date, source, explicit_cycle_days, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                raw_name,
                norm,
                category,
                quantity,
                unit,
                purchase_date,
                consumed_date,
                source,
                explicit_cycle,
                notes,
                now,
            ),
        )
        imported_history_count += 1

        # Track latest entry per item to sync into inventory if requested
        prev = latest_per_item.get(norm)
        if prev is None or purchase_date >= prev["purchase_date"]:
            latest_per_item[norm] = {
                "name": raw_name,
                "normalized_name": norm,
                "category": category,
                "storage_location": storage_location,
                "quantity": quantity,
                "unit": unit,
                "purchase_date": purchase_date,
                "expiry_date": expiry_date,
                "consumed_date": consumed_date,
                "notes": notes,
            }

    synced_inventory_count = 0
    if sync_to_inventory:
        for norm, info in latest_per_item.items():
            # Only create active inventory item if latest purchase wasn't marked consumed and qty > 0
            if info["consumed_date"] or info["quantity"] <= 0:
                continue
            existing = conn.execute(
                "SELECT id FROM items WHERE user_id = ? AND normalized_name = ? AND status = 'active' LIMIT 1",
                (user_id, norm),
            ).fetchone()
            if existing:
                continue
            conn.execute(
                """
                INSERT INTO items (
                    user_id, name, normalized_name, category, storage_location, quantity, unit,
                    purchase_date, expiry_date, status, ai_notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
                """,
                (
                    user_id,
                    info["name"],
                    info["normalized_name"],
                    info["category"],
                    info["storage_location"],
                    info["quantity"],
                    info["unit"],
                    info["purchase_date"],
                    info["expiry_date"],
                    info["notes"] or "從初始／歷史資料匯入",
                    now,
                    now,
                ),
            )
            synced_inventory_count += 1

    if preview_token in _PREVIEW_CACHE:
        _PREVIEW_CACHE.pop(preview_token, None)

    return {
        "imported_history_count": imported_history_count,
        "synced_inventory_count": synced_inventory_count,
        "skipped_count": skipped_count,
        "warnings": warnings[:20],
    }


def generate_template(fmt: str) -> tuple[bytes, str, str]:
    """Return (bytes, media_type, filename) for sample initial habit import templates."""
    today = date.today()
    headers = [
        "品名",
        "分類",
        "存放位置",
        "數量",
        "單位",
        "購買日期",
        "有效期限",
        "平均購買週期(天)",
        "用完日期",
        "備註",
    ]
    sample_rows = [
        [
            "全脂鮮乳",
            "乳製品與蛋",
            "冷藏",
            "2",
            "瓶",
            (today.replace(day=1)).isoformat(),
            today.isoformat(),
            "7",
            "",
            "早餐常備",
        ],
        [
            "洗碗精",
            "日用與清潔",
            "廚房",
            "1",
            "瓶",
            today.isoformat(),
            "",
            "45",
            "",
            "環保補充瓶",
        ],
        [
            "雞蛋",
            "乳製品與蛋",
            "冷藏",
            "1",
            "盒",
            today.isoformat(),
            "",
            "10",
            "",
            "10入裝",
        ],
    ]

    fmt_lower = fmt.lower()
    if fmt_lower == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        writer.writerows(sample_rows)
        data = buf.getvalue().encode("utf-8-sig")
        return data, "text/csv; charset=utf-8", "initial_habits_template.csv"

    if fmt_lower == "json":
        records = [dict(zip(headers, row)) for row in sample_rows]
        data = json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8")
        return data, "application/json; charset=utf-8", "initial_habits_template.json"

    if fmt_lower == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "初始購買習慣資料"
        ws.append(headers)
        for row in sample_rows:
            ws.append(row)
        out = io.BytesIO()
        wb.save(out)
        return (
            out.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "initial_habits_template.xlsx",
        )

    raise ValueError("僅支援 csv、json 或 xlsx 範本格式。")
