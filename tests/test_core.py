"""Comprehensive unit and API integration tests for SmartInventoryAI."""

from __future__ import annotations

import io
import json
import os
from datetime import date, timedelta

import openpyxl
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def test_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_inventory.db"
    monkeypatch.setenv("SMART_INVENTORY_DB", str(db_file))
    from backend.database import init_db
    init_db()
    return db_file


def _d(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def test_expiry_service_classifications(test_db):
    from backend.services.expiry_service import evaluate_item_expiry

    today = date(2026, 12, 1)
    assert evaluate_item_expiry({"expiry_date": "2026-11-30"}, warn_days=7, urgent_days=3, today=today)["expiry_status"] == "expired"
    assert evaluate_item_expiry({"expiry_date": "2026-12-01"}, warn_days=7, urgent_days=3, today=today)["expiry_status"] == "urgent"
    assert evaluate_item_expiry({"expiry_date": "2026-12-04"}, warn_days=7, urgent_days=3, today=today)["expiry_status"] == "urgent"
    assert evaluate_item_expiry({"expiry_date": "2026-12-07"}, warn_days=7, urgent_days=3, today=today)["expiry_status"] == "warning"
    assert evaluate_item_expiry({"expiry_date": "2026-12-20"}, warn_days=7, urgent_days=3, today=today)["expiry_status"] == "safe"
    assert evaluate_item_expiry({"expiry_date": None}, warn_days=7, urgent_days=3, today=today)["expiry_status"] == "unknown"


def test_habit_engine_all_four_recommendations(test_db):
    from backend.database import get_connection, normalize_name, now_iso
    from backend.services.habit_engine import analyze_habits

    now = now_iso()
    with get_connection() as conn:
        # 1. 暫時不需購買 (cycle 30d, bought 5d ago, stock 2)
        conn.execute(
            "INSERT INTO items (name, normalized_name, category, quantity, unit, purchase_date, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            ("洗髮精", normalize_name("洗髮精"), "個人保養與衛浴", 2, "瓶", _d(-5), now, now),
        )
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, source, explicit_cycle_days, created_at) VALUES (?, ?, ?, ?, ?, ?, 'initial', ?, ?)",
            ("洗髮精", normalize_name("洗髮精"), "個人保養與衛浴", 2, "瓶", _d(-35), 30, now),
        )
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, source, created_at) VALUES (?, ?, ?, ?, ?, ?, 'usage', ?)",
            ("洗髮精", normalize_name("洗髮精"), "個人保養與衛浴", 2, "瓶", _d(-5), now),
        )

        # 2. 建議少量購買 (cycle 20d, bought 14d ago -> 70% progress, stock 1)
        conn.execute(
            "INSERT INTO items (name, normalized_name, category, quantity, unit, purchase_date, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            ("衛生紙", normalize_name("衛生紙"), "日用與清潔", 1, "袋", _d(-14), now, now),
        )
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, source, explicit_cycle_days, created_at) VALUES (?, ?, ?, ?, ?, ?, 'initial', ?, ?)",
            ("衛生紙", normalize_name("衛生紙"), "日用與清潔", 1, "袋", _d(-34), 20, now),
        )
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, source, created_at) VALUES (?, ?, ?, ?, ?, ?, 'usage', ?)",
            ("衛生紙", normalize_name("衛生紙"), "日用與清潔", 1, "袋", _d(-14), now),
        )

        # 3. 建議購買 (cycle 10d, bought 10d ago, stock 0 consumed)
        conn.execute(
            "INSERT INTO items (name, normalized_name, category, quantity, unit, purchase_date, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'consumed', ?, ?)",
            ("燕麥奶", normalize_name("燕麥奶"), "飲品與茶水", 0, "瓶", _d(-10), now, now),
        )
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, consumed_date, source, explicit_cycle_days, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'initial', ?, ?)",
            ("燕麥奶", normalize_name("燕麥奶"), "飲品與茶水", 1, "瓶", _d(-20), _d(-10), 10, now),
        )
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, consumed_date, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'usage', ?)",
            ("燕麥奶", normalize_name("燕麥奶"), "飲品與茶水", 1, "瓶", _d(-10), _d(-1), now),
        )

        # 4a. 請使用者確認 (insufficient info: single record, no cycle, no consumed_date)
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, source, created_at) VALUES (?, ?, ?, ?, ?, ?, 'initial', ?)",
            ("醬油膏", normalize_name("醬油膏"), "調味與乾貨", 1, "瓶", _d(-12), now),
        )

        # 4b. 請使用者確認 (stale stock anomaly: cycle 10d, bought 40d ago, still shows stock 1, created==updated)
        conn.execute(
            "INSERT INTO items (name, normalized_name, category, quantity, unit, purchase_date, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            ("咖啡豆", normalize_name("咖啡豆"), "飲品與茶水", 1, "包", _d(-40), now, now),
        )
        conn.execute(
            "INSERT INTO purchase_history (item_name, normalized_name, category, quantity, unit, purchase_date, source, explicit_cycle_days, created_at) VALUES (?, ?, ?, ?, ?, ?, 'initial', ?, ?)",
            ("咖啡豆", normalize_name("咖啡豆"), "飲品與茶水", 1, "包", _d(-40), 10, now),
        )

        habits = {h["item_name"]: h for h in analyze_habits(conn)}

    assert habits["洗髮精"]["recommendation_label"] == "暫時不需購買"
    assert habits["洗髮精"]["blended_cycle_days"] is not None
    assert habits["洗髮精"]["usage_weight"] > 0

    assert habits["衛生紙"]["recommendation_label"] == "建議少量購買"
    assert habits["燕麥奶"]["recommendation_label"] == "建議購買"
    assert habits["醬油膏"]["recommendation_label"] == "請使用者確認"
    assert habits["咖啡豆"]["recommendation_label"] == "請使用者確認"


def test_import_csv_big5_json_and_xlsx(test_db):
    from backend.database import get_connection
    from backend.services.import_service import commit_import, generate_template, parse_uploaded_file

    # Big5 CSV
    csv_text = "品名,分類,數量,單位,購買日期,平均購買週期(天)\n紅茶包,飲品與茶水,1,盒,2026/11/20,15\n"
    p_csv = parse_uploaded_file("habits_big5.csv", csv_text.encode("cp950"))
    assert p_csv["total_rows"] == 1
    assert p_csv["suggested_mapping"]["name"] == "品名"
    assert p_csv["suggested_mapping"]["explicit_cycle_days"] == "平均購買週期(天)"

    # JSON
    json_bytes = json.dumps(
        [{"name": "海苔", "category": "零食與烘焙", "quantity": 2, "purchase_date": "2026-11-25", "cycle_days": 14}],
        ensure_ascii=False,
    ).encode("utf-8")
    p_json = parse_uploaded_file("habits.json", json_bytes)
    assert p_json["total_rows"] == 1
    assert p_json["suggested_mapping"]["name"] == "name"

    # XLSX
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["品名", "分類", "數量", "購買日期", "有效期限", "購買週期"])
    ws.append(["優格", "乳製品與蛋", 3, "2026-11-28", "2026-12-05", 7])
    buf = io.BytesIO()
    wb.save(buf)
    p_xlsx = parse_uploaded_file("habits.xlsx", buf.getvalue())
    assert p_xlsx["total_rows"] == 1

    with get_connection() as conn:
        res = commit_import(
            conn=conn,
            preview_token=p_xlsx["preview_token"],
            mapping=p_xlsx["suggested_mapping"],
            source="initial",
            sync_to_inventory=True,
        )
        assert res["imported_history_count"] == 1
        assert res["synced_inventory_count"] == 1

    # Templates
    for fmt in ("csv", "json", "xlsx"):
        data, _, fname = generate_template(fmt)
        assert len(data) > 20
        assert fname.endswith(fmt)


def test_api_end_to_end_and_demo_data(test_db, monkeypatch):
    from backend.main import app
    from backend.services.ai_service import _env_cloud_config

    # Verify .env cloud auto-detection when GEMINI_API_KEY is set without AI_BACKEND
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaTestServerKey123456")
    monkeypatch.delenv("AI_BACKEND", raising=False)
    cloud_cfg = _env_cloud_config()
    assert cloud_cfg is not None and cloud_cfg["provider"] == "gemini"
    # Force builtin during automated unit tests so we don't hit external APIs
    monkeypatch.setenv("AI_BACKEND", "builtin")

    with TestClient(app) as client_anon:
        # Unauthenticated data requests return 401
        assert client_anon.get("/api/dashboard").status_code == 401
        assert client_anon.get("/api/auth/me").json()["authenticated"] is False

    with TestClient(app) as client_a, TestClient(app) as client_b:
        # Register User A
        reg_a = client_a.post(
            "/api/auth/register",
            json={"username": "alice", "password": "password123", "display_name": "Alice家"},
        )
        assert reg_a.status_code == 201
        assert reg_a.json()["user"]["username"] == "alice"
        assert client_a.get("/api/auth/me").json()["authenticated"] is True

        # Logout & Login with wrong/right password
        assert client_a.post("/api/auth/logout").status_code == 200
        assert client_a.get("/api/dashboard").status_code == 401
        assert client_a.post("/api/auth/login", json={"username": "alice", "password": "wrong"}).status_code == 401
        assert client_a.post("/api/auth/login", json={"username": "alice", "password": "password123"}).status_code == 200

        # Register User B
        reg_b = client_b.post(
            "/api/auth/register",
            json={"username": "bob", "password": "password123", "display_name": "Bob家"},
        )
        assert reg_b.status_code == 201

        # Load demo data ONLY for User A
        r = client_a.post("/api/demo/load")
        assert r.status_code == 200
        assert r.json()["ok"] is True

        # User B must remain completely isolated (0 items, 0 history)
        dash_b = client_b.get("/api/dashboard").json()
        assert dash_b["kpis"]["active_items_count"] == 0
        assert dash_b["kpis"]["history_count"] == 0

        # Dashboard checks for User A
        dash = client_a.get("/api/dashboard").json()
        assert dash["kpis"]["active_items_count"] > 0
        assert dash["kpis"]["expiring_alerts_count"] > 0
        assert dash["habit_counts"]["recommend_buy"] >= 1
        assert dash["habit_counts"]["recommend_small_buy"] >= 1
        assert dash["habit_counts"]["needs_confirmation"] >= 1
        assert dash["habit_counts"]["no_need_to_buy"] >= 1

        # Habits endpoint covers all 4 exact Chinese labels
        habits = client_a.get("/api/habits").json()["habits"]
        labels = {h["recommendation_label"] for h in habits}
        assert labels == {"暫時不需購買", "建議少量購買", "建議購買", "請使用者確認"}

        # Confirm habit resolves needs_confirmation
        confirm_res = client_a.post(
            "/api/habits/confirm",
            json={
                "normalized_name": "特級初榨橄欖油",
                "action": "set_cycle",
                "explicit_cycle_days": 90,
            },
        )
        assert confirm_res.status_code == 200
        assert confirm_res.json()["habit"]["recommendation_label"] == "暫時不需購買"

        # Settings return active background AI engine with no API key fields
        s_get = client_a.get("/api/settings")
        assert s_get.status_code == 200
        s_data = s_get.json()
        assert s_data["ai_engine"]["ready"] is True
        assert "gemini_api_key" not in s_data

        # AI recognize works out-of-the-box with receipt mode & no user API key
        ai_ok = client_a.post(
            "/api/ai/recognize",
            data={"text": "光泉鮮乳 2 瓶、雞蛋 1 盒、洗碗精 1 瓶", "mode": "receipt"},
        )
        assert ai_ok.status_code == 200
        rec_items = ai_ok.json()["items"]
        assert len(rec_items) >= 3
        cats = {it["name"]: it["category"] for it in rec_items}
        assert any("乳製品" in c for c in cats.values())
        assert any("日用與清潔" in c for c in cats.values())

        # AI advice works out-of-the-box with no user API key
        adv_ok = client_a.post("/api/ai/advice", json={})
        assert adv_ok.status_code == 200
        assert len(adv_ok.json()["advice"]) > 10

        # AI chat works for User A and does not leak User B's data
        client_b.post("/api/items", json={"name": "秘密松露醬", "quantity": 1, "unit": "罐"})
        chat_res = client_a.post("/api/ai/chat", json={"message": "這週應該買什麼？", "history": []})
        assert chat_res.status_code == 200
        assert len(chat_res.json()["reply"]) > 5
        assert "秘密松露醬" not in chat_res.json()["reply"]

        chat_item_res = client_a.post("/api/ai/chat", json={"message": "鮮乳還有嗎？", "history": []})
        assert chat_item_res.status_code == 200
        assert "鮮乳" in chat_item_res.json()["reply"]

        # Built-in text classifier direct unit test
        from backend.services.ai_service import builtin_recognize_text
        built = builtin_recognize_text("全聯買了光泉鮮乳 2 瓶、嫩豆腐一盒、洗碗精 1 瓶")
        assert len(built["items"]) == 3
        assert built["items"][0]["quantity"] == 2.0
        assert built["items"][0]["category"] == "乳製品與蛋"
        assert built["items"][1]["category"] == "生鮮蔬果"
        assert built["items"][2]["category"] == "日用與清潔"

        # Create, consume, restock item lifecycle for User A + cross-user 404 isolation
        created = client_a.post(
            "/api/items",
            json={
                "name": "有機豆皮",
                "category": "生鮮蔬果",
                "storage_location": "冷藏",
                "quantity": 2,
                "unit": "包",
                "expiry_date": _d(2),
            },
        )
        assert created.status_code == 201
        item_id = created.json()["id"]
        assert created.json()["expiry_status"] == "urgent"

        # User B cannot edit or delete User A's item
        assert client_b.put(f"/api/items/{item_id}", json={"quantity": 99}).status_code == 404
        assert client_b.delete(f"/api/items/{item_id}").status_code == 404

        consumed = client_a.post(f"/api/items/{item_id}/consume", json={})
        assert consumed.status_code == 200
        assert consumed.json()["status"] == "consumed"

        restocked = client_a.post(f"/api/items/{item_id}/restock", json={"quantity": 1})
        assert restocked.status_code == 200
        assert restocked.json()["status"] == "active"
        assert restocked.json()["quantity"] == 1.0

        # Clear all history for User A keeps active items intact and does not affect User B
        client_b.post(
            "/api/history",
            json={"item_name": "Bob牛奶", "quantity": 1, "purchase_date": _d(-1), "source": "initial"},
        )
        clear_res = client_a.delete("/api/history")
        assert clear_res.status_code == 200
        assert clear_res.json()["deleted_count"] > 0
        assert client_a.get("/api/history").json()["history"] == []
        assert client_a.get("/api/items").json()["total"] > 0
        assert len(client_b.get("/api/history").json()["history"]) == 2


def test_bedroom_location_gmail_and_google_oauth(test_db, monkeypatch):
    from backend.main import app

    monkeypatch.setenv("AI_BACKEND", "builtin")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-client-id.apps.googleusercontent.com")

    async def fake_verify(credential: str, expected_client_id: str):
        assert expected_client_id == "test-google-client-id.apps.googleusercontent.com"
        if credential == "bad-token-value":
            raise ValueError("Google 登入憑證無效或已過期，請重新登入。")
        return {
            "sub": "google-sub-12345",
            "email": "my.family@gmail.com",
            "name": "幸福一家人",
            "picture": "https://example.com/avatar.png",
        }

    monkeypatch.setattr("backend.main.verify_google_id_token", fake_verify)

    with TestClient(app) as client:
        # Meta includes "臥室"
        meta = client.get("/api/meta").json()
        assert "臥室" in meta["storage_locations"]

        # Auth config reflects GOOGLE_CLIENT_ID
        cfg = client.get("/api/auth/config").json()
        assert cfg["google_login_enabled"] is True
        assert cfg["google_client_id"] == "test-google-client-id.apps.googleusercontent.com"
        assert cfg["persistent_db"] is False

        # Gmail email registration + remember_me=True sets persistent Max-Age cookie
        reg_gmail = client.post(
            "/api/auth/register",
            json={
                "username": "Home.User@gmail.com",
                "password": "password123",
                "display_name": "小美家",
                "remember_me": True,
            },
        )
        assert reg_gmail.status_code == 201
        assert reg_gmail.json()["user"]["email"] == "home.user@gmail.com"
        assert "Max-Age=" in reg_gmail.headers.get("set-cookie", "")

        # Create item in "臥室"
        bedroom_item = client.post(
            "/api/items",
            json={
                "name": "護手霜",
                "category": "個人保養與衛浴",
                "storage_location": "臥室",
                "quantity": 1,
                "unit": "條",
            },
        )
        assert bedroom_item.status_code == 201
        assert bedroom_item.json()["storage_location"] == "臥室"

        # remember_me=False omits Max-Age (session cookie)
        client.post("/api/auth/logout")
        login_no_mem = client.post(
            "/api/auth/login",
            json={
                "username": "home.user@gmail.com",
                "password": "password123",
                "remember_me": False,
            },
        )
        assert login_no_mem.status_code == 200
        assert "Max-Age=" not in login_no_mem.headers.get("set-cookie", "")

    # Google Sign-In flow: creates account once, remembers user on repeat login
    with TestClient(app) as g_client:
        bad = g_client.post("/api/auth/google", json={"credential": "bad-token-value"})
        assert bad.status_code == 401

        g1 = g_client.post("/api/auth/google", json={"credential": "valid-google-jwt-1", "remember_me": True})
        assert g1.status_code == 200
        uid1 = g1.json()["user"]["id"]
        assert g1.json()["user"]["email"] == "my.family@gmail.com"
        assert g1.json()["user"]["auth_provider"] == "google"
        assert "Max-Age=" in g1.headers.get("set-cookie", "")

        # Google user saves an item
        g_client.post(
            "/api/items",
            json={"name": "床頭面紙", "storage_location": "臥室", "quantity": 2, "unit": "包"},
        )

        # Password login against google-only account gives helpful error
        g_client.post("/api/auth/logout")
        pw_try = g_client.post(
            "/api/auth/login",
            json={"username": "my.family@gmail.com", "password": "anypassword"},
        )
        assert pw_try.status_code == 400

        # Logging in again via Google restores the exact same user & existing data
        g2 = g_client.post("/api/auth/google", json={"credential": "valid-google-jwt-2", "remember_me": True})
        assert g2.status_code == 200
        assert g2.json()["user"]["id"] == uid1
        items = g_client.get("/api/items").json()["items"]
        assert len(items) == 1
        assert items[0]["name"] == "床頭面紙"
        assert items[0]["storage_location"] == "臥室"


def test_gmail_reminders_scheduler_and_monthly_report(test_db, monkeypatch):
    import asyncio
    from datetime import datetime
    from backend.main import app
    from backend.services.reminder_scheduler import TAIPEI_TZ, process_due_reminders

    monkeypatch.setenv("AI_BACKEND", "builtin")
    monkeypatch.setenv("DISABLE_SCHEDULER", "true")

    with TestClient(app) as client:
        # HEAD / should succeed (200)
        assert client.head("/").status_code == 200

        reg = client.post(
            "/api/auth/register",
            json={
                "username": "family.reminder@gmail.com",
                "password": "password123",
                "display_name": "林家小廚",
            },
        )
        assert reg.status_code == 201
        assert client.post("/api/demo/load").status_code == 200

        # Invalid reminder time rejected
        bad_time = client.put("/api/settings", json={"reminder_time": "25:99"})
        assert bad_time.status_code == 422

        # Save Gmail reminder + custom time + monthly report preferences
        put_res = client.put(
            "/api/settings",
            json={
                "expiry_warn_days": 7,
                "expiry_urgent_days": 3,
                "email_reminders_enabled": True,
                "reminder_email": "family.reminder@gmail.com",
                "reminder_time": "09:00",
                "monthly_report_enabled": True,
                "monthly_report_day": 1,
            },
        )
        assert put_res.status_code == 200
        s = put_res.json()
        assert s["email_reminders_enabled"] is True
        assert s["reminder_email"] == "family.reminder@gmail.com"
        assert s["reminder_time"] == "09:00"
        assert s["monthly_report_enabled"] is True
        assert s["monthly_report_day"] == 1

        # GET settings matches
        get_s = client.get("/api/settings").json()
        assert get_s["reminder_time"] == "09:00"
        assert get_s["monthly_report_enabled"] is True

        # Monthly consumer tendency report returns plain-language fields
        rep_res = client.get("/api/reports/monthly")
        assert rep_res.status_code == 200
        rep = rep_res.json()
        assert rep["persona_title"]
        assert rep["headline"]
        assert len(rep["top_categories"]) >= 1
        assert len(rep["top_repeat_items"]) >= 1
        assert rep["shopping_rhythm"]
        assert rep["waste_check"]
        assert len(rep["tips"]) >= 1

        # Test email preview works even without provider env vars
        prev_res = client.post("/api/reminders/send-test", json={"kind": "monthly"})
        assert prev_res.status_code == 200
        prev_data = prev_res.json()
        assert prev_data["sent"] is False
        assert prev_data["to"] == "family.reminder@gmail.com"
        assert "消費傾向月報" in prev_data["subject"]

        # Test real email delivery + scheduler when email webhook is mocked
        sent_log: list[dict[str, str]] = []

        async def fake_send(to_email: str, subject: str, text_body: str, html_body: str = ""):
            sent_log.append({"to": to_email, "subject": subject})
            return {"sent": True, "provider": "gmail_bridge", "to": to_email}

        monkeypatch.setenv("EMAIL_WEBHOOK_URL", "https://script.google.com/macros/s/demo/exec")
        monkeypatch.setattr("backend.services.email_service.send_email", fake_send)

        real_test = client.post("/api/reminders/send-test", json={"kind": "daily"})
        assert real_test.status_code == 200
        assert real_test.json()["sent"] is True
        assert len(sent_log) == 1

        sent_log.clear()

        # Before 09:00 -> scheduler should NOT send
        early_dt = datetime(2026, 12, 1, 8, 30, tzinfo=TAIPEI_TZ)
        r_early = asyncio.run(process_due_reminders(now_taipei=early_dt, app_url="https://nuk1.onrender.com"))
        assert r_early["daily_sent"] == 0
        assert r_early["monthly_sent"] == 0

        # At 09:15 on the 1st -> sends BOTH daily reminder and monthly report once
        due_dt = datetime(2026, 12, 1, 9, 15, tzinfo=TAIPEI_TZ)
        r_due = asyncio.run(process_due_reminders(now_taipei=due_dt, app_url="https://nuk1.onrender.com"))
        assert r_due["daily_sent"] == 1
        assert r_due["monthly_sent"] == 1
        assert len(sent_log) == 2

        # Calling again same day does NOT duplicate
        r_dup = asyncio.run(process_due_reminders(now_taipei=due_dt, app_url="https://nuk1.onrender.com"))
        assert r_dup["daily_sent"] == 0
        assert r_dup["monthly_sent"] == 0

        # Turning off email_reminders_enabled stops future daily emails
        client.put("/api/settings", json={"email_reminders_enabled": False, "monthly_report_enabled": False})
        next_dt = datetime(2026, 12, 2, 9, 15, tzinfo=TAIPEI_TZ)
        r_off = asyncio.run(process_due_reminders(now_taipei=next_dt, app_url="https://nuk1.onrender.com"))
        assert r_off["daily_sent"] == 0
        assert r_off["monthly_sent"] == 0
