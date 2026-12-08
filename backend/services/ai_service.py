"""Zero-API-key background AI service: optional .env cloud -> local Ollama (qwen2.5vl:3b) -> built-in TW smart fallback."""

from __future__ import annotations

import base64
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional

import httpx
from dotenv import load_dotenv

from backend.models import CATEGORIES, STORAGE_LOCATIONS

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)


class AIProviderError(Exception):
    """Raised when the active AI backend cannot fulfill a request."""


# Comprehensive Taiwan household & grocery dictionary for built-in zero-dependency fallback
# Format: (keyword, category, storage_location, default_unit, shelf_life_days, storage_tip)
_BUILTIN_RULES: list[tuple[str, str, str, str, Optional[int], str]] = [
    # 乳製品與蛋
    ("鮮乳", "乳製品與蛋", "冷藏", "瓶", 10, "請冷藏保存於 4°C 以下，開封後建議 3-5 天內飲用完畢"),
    ("牛奶", "乳製品與蛋", "冷藏", "瓶", 10, "請冷藏保存於 4°C 以下，開封後儘早飲用"),
    ("優格", "乳製品與蛋", "冷藏", "盒", 14, "請全程冷藏，取用時使用乾淨湯匙"),
    ("優酪乳", "乳製品與蛋", "冷藏", "瓶", 14, "請冷藏保存並於效期內飲用"),
    ("起司", "乳製品與蛋", "冷藏", "包", 30, "開封後請密封冷藏避免乾燥發霉"),
    ("乳酪", "乳製品與蛋", "冷藏", "包", 30, "開封後請密封冷藏"),
    ("奶油", "乳製品與蛋", "冷藏", "條", 60, "建議密封冷藏或分切冷凍"),
    ("雞蛋", "乳製品與蛋", "冷藏", "盒", 14, "建議尖端朝下放置於冰箱內層保存"),
    ("鴨蛋", "乳製品與蛋", "冷藏", "盒", 21, "請冷藏保存"),
    ("皮蛋", "乳製品與蛋", "常溫儲藏", "盒", 60, "放置陰涼通風處即可"),
    ("鹹蛋", "乳製品與蛋", "冷藏", "盒", 30, "建議冷藏保鮮"),
    # 生鮮蔬果
    ("豆腐", "生鮮蔬果", "冷藏", "盒", 7, "生鮮豆製品效期較短，建議儘速料理"),
    ("豆干", "生鮮蔬果", "冷藏", "包", 10, "請冷藏保存並注意包裝膨脹"),
    ("高麗菜", "生鮮蔬果", "冷藏", "顆", 10, "用紙巾包裹放入保鮮袋冷藏"),
    ("青菜", "生鮮蔬果", "冷藏", "把", 5, "葉菜類建議 3-5 天內食用完畢"),
    ("菠菜", "生鮮蔬果", "冷藏", "把", 4, "葉菜類易黃葉，請儘早烹調"),
    ("小白菜", "生鮮蔬果", "冷藏", "把", 4, "請用廚房紙巾包覆冷藏"),
    ("花椰菜", "生鮮蔬果", "冷藏", "顆", 7, "冷藏保存或川燙後冷凍"),
    ("紅蘿蔔", "生鮮蔬果", "冷藏", "根", 21, "擦乾表面水氣後冷藏"),
    ("洋蔥", "生鮮蔬果", "常溫儲藏", "顆", 21, "放置陰涼通風處，勿密封潮濕"),
    ("馬鈴薯", "生鮮蔬果", "常溫儲藏", "顆", 21, "避光陰涼存放，若發芽請勿食用"),
    ("蕃茄", "生鮮蔬果", "冷藏", "盒", 7, "熟度高時移入冷藏保鮮"),
    ("番茄", "生鮮蔬果", "冷藏", "盒", 7, "熟度高時移入冷藏保鮮"),
    ("奇異果", "生鮮蔬果", "冷藏", "顆", 14, "未熟可先放常溫，變軟後移至冷藏"),
    ("蘋果", "生鮮蔬果", "冷藏", "顆", 14, "裝袋冷藏可保持脆度"),
    ("香蕉", "生鮮蔬果", "常溫儲藏", "串", 6, "常溫吊掛通風，勿直接冷凍帶皮"),
    ("草莓", "生鮮蔬果", "冷藏", "盒", 4, "極易碰傷發霉，吃之前再清洗"),
    ("橘子", "生鮮蔬果", "常溫儲藏", "顆", 14, "放置通風陰涼處"),
    ("芭樂", "生鮮蔬果", "冷藏", "顆", 10, "套袋冷藏可防失水"),
    ("木瓜", "生鮮蔬果", "冷藏", "顆", 7, "熟成後冷藏保存"),
    ("玉米", "生鮮蔬果", "冷藏", "根", 7, "連殼冷藏或煮熟後冷凍"),
    ("菇", "生鮮蔬果", "冷藏", "包", 7, "勿先水洗，用紙袋或原包裝冷藏"),
    ("蔥", "生鮮蔬果", "冷藏", "把", 7, "切段冷凍可大幅延長保存期限"),
    ("蒜", "生鮮蔬果", "常溫儲藏", "袋", 30, "放置通風乾燥處"),
    # 肉類與海鮮
    ("雞腿", "肉類與海鮮", "冷藏", "盒", 4, "生鮮肉品建議 3 天內烹調或改放冷凍"),
    ("雞胸", "肉類與海鮮", "冷藏", "盒", 4, "若兩天內不煮請分裝冷凍"),
    ("豬肉", "肉類與海鮮", "冷藏", "盒", 4, "生鮮豬肉請儘早料理或冷凍"),
    ("肉片", "肉類與海鮮", "冷凍", "盒", 30, "分裝冷凍避免反覆解凍"),
    ("絞肉", "肉類與海鮮", "冷藏", "盒", 3, "絞肉接觸面積大，建議當日或隔日料理"),
    ("牛肉", "肉類與海鮮", "冷藏", "盒", 4, "請冷藏於低溫層或真空冷凍"),
    ("牛排", "肉類與海鮮", "冷凍", "片", 45, "建議密封冷凍保存"),
    ("鮭魚", "肉類與海鮮", "冷凍", "片", 45, "海鮮建議密封冷凍，烹調前冷藏解凍"),
    ("鯖魚", "肉類與海鮮", "冷凍", "片", 45, "密封冷凍保存"),
    ("蝦", "肉類與海鮮", "冷凍", "盒", 30, "海鮮易腐敗，建議冷凍保存"),
    ("蛤蜊", "肉類與海鮮", "冷藏", "袋", 3, "需保持濕潤冷藏並儘快吐沙料理"),
    ("魚", "肉類與海鮮", "冷藏", "尾", 3, "生鮮魚類請於 2-3 天內料理"),
    # 冷凍食品
    ("水餃", "冷凍食品", "冷凍", "包", 90, "冷凍保存於 -18°C 以下"),
    ("湯圓", "冷凍食品", "冷凍", "盒", 90, "冷凍保存避免解凍沾黏"),
    ("抓餅", "冷凍食品", "冷凍", "包", 120, "冷凍密封保存"),
    ("冰淇淋", "冷凍食品", "冷凍", "桶", 120, "放置冷凍庫深處維持低溫"),
    ("雞塊", "冷凍食品", "冷凍", "包", 120, "冷凍保存，開封後夾緊封口"),
    ("冷凍", "冷凍食品", "冷凍", "包", 90, "冷凍密封保存"),
    # 飲品與茶水
    ("豆漿", "飲品與茶水", "冷藏", "瓶", 10, "冷藏保存，開封後 3-5 天內喝完"),
    ("綠茶", "飲品與茶水", "常溫儲藏", "瓶", 180, "陰涼處保存，開封後請冷藏"),
    ("紅茶", "飲品與茶水", "常溫儲藏", "盒", 180, "乾燥密封保存；瓶裝開封後請冷藏"),
    ("咖啡", "飲品與茶水", "廚房", "包", 120, "密封避光保存以保留香氣"),
    ("可樂", "飲品與茶水", "常溫儲藏", "罐", 270, "避光存放，冰鎮後風味更佳"),
    ("汽水", "飲品與茶水", "常溫儲藏", "瓶", 240, "避光常溫存放"),
    ("果汁", "飲品與茶水", "冷藏", "瓶", 14, "冷藏保存並注意有效日期"),
    ("礦泉水", "飲品與茶水", "常溫儲藏", "箱", 365, "避免陽光直射"),
    ("茶包", "飲品與茶水", "廚房", "盒", 365, "放置乾燥陰涼處防潮"),
    ("燕麥奶", "飲品與茶水", "常溫儲藏", "瓶", 180, "未開封可常溫，開封後務必冷藏"),
    ("蜂蜜柚子茶", "飲品與茶水", "冷藏", "罐", 180, "開封後建議冷藏並使用乾燥湯匙"),
    # 調味與乾貨
    ("白米", "調味與乾貨", "廚房", "包", 180, "建議倒入密封米缸或冷藏防米蟲"),
    ("米", "調味與乾貨", "廚房", "包", 180, "密封乾燥保存"),
    ("麵條", "調味與乾貨", "廚房", "包", 240, "密封防潮存放"),
    ("義大利麵", "調味與乾貨", "廚房", "包", 365, "乾燥陰涼保存"),
    ("橄欖油", "調味與乾貨", "廚房", "瓶", 365, "遠離瓦斯爐高溫並避光存放"),
    ("沙拉油", "調味與乾貨", "廚房", "瓶", 365, "陰涼避光處保存"),
    ("醬油", "調味與乾貨", "廚房", "瓶", 365, "開封後建議冷藏以維持鮮味"),
    ("鹽", "調味與乾貨", "廚房", "包", 730, "密封防潮"),
    ("糖", "調味與乾貨", "廚房", "包", 540, "密封防螞蟻與受潮"),
    ("醋", "調味與乾貨", "廚房", "瓶", 540, "陰涼處密封保存"),
    ("胡椒", "調味與乾貨", "廚房", "罐", 365, "遠離蒸氣避免結塊"),
    ("咖哩", "調味與乾貨", "廚房", "盒", 365, "開封後密封冷藏"),
    # 零食與烘焙
    ("吐司", "零食與烘焙", "常溫儲藏", "條", 5, "常溫 3-5 天內吃完，或分裝冷凍延長保存"),
    ("麵包", "零食與烘焙", "常溫儲藏", "個", 4, "手工麵包保存期短，可冷凍回烤"),
    ("餅乾", "零食與烘焙", "客廳", "盒", 150, "開封後請密封夾緊避免軟化"),
    ("洋芋片", "零食與烘焙", "客廳", "包", 120, "未吃完請用封口夾密封"),
    ("堅果", "零食與烘焙", "客廳", "罐", 120, "建議密封冷藏避免油脂油耗味"),
    ("巧克力", "零食與烘焙", "冷藏", "盒", 180, "室溫高時建議放冷藏保存"),
    ("麥片", "零食與烘焙", "廚房", "罐", 180, "密封防潮存放"),
    ("海苔", "零食與烘焙", "客廳", "包", 150, "極易受潮，請確實壓緊夾鏈袋"),
    ("布丁", "零食與烘焙", "冷藏", "組", 14, "請全程冷藏保存"),
    # 日用與清潔
    ("衛生紙", "日用與清潔", "常溫儲藏", "串", None, "放置乾燥處避免受潮"),
    ("濕紙巾", "日用與清潔", "客廳", "包", None, "每次抽取後請貼緊封口貼紙防乾"),
    ("廚房紙巾", "日用與清潔", "廚房", "捲", None, "保持乾燥存放"),
    ("洗碗精", "日用與清潔", "廚房", "瓶", None, "放置水槽旁陰涼處"),
    ("洗衣精", "日用與清潔", "浴室", "瓶", None, "蓋緊瓶蓋避免變質"),
    ("洗衣球", "日用與清潔", "浴室", "盒", None, "請務必密封乾燥，避免孩童誤拿"),
    ("垃圾袋", "日用與清潔", "廚房", "捲", None, "常溫收納即可"),
    ("保鮮膜", "日用與清潔", "廚房", "捲", None, "放置廚房抽屜"),
    ("漂白水", "日用與清潔", "浴室", "瓶", None, "避光直立存放並遠離孩童"),
    # 個人保養與衛浴
    ("沐浴乳", "個人保養與衛浴", "浴室", "瓶", None, "放置浴室通風處"),
    ("洗髮精", "個人保養與衛浴", "浴室", "瓶", None, "放置浴室架上避免積水"),
    ("潤髮乳", "個人保養與衛浴", "浴室", "瓶", None, "常溫避光保存"),
    ("洗面乳", "個人保養與衛浴", "浴室", "條", None, "使用後蓋緊瓶蓋"),
    ("牙膏", "個人保養與衛浴", "浴室", "條", None, "常溫乾燥保存"),
    ("牙刷", "個人保養與衛浴", "浴室", "支", None, "建議每 2-3 個月更換一次"),
    ("乳液", "個人保養與衛浴", "臥室", "瓶", 365, "避免高溫陽光直射"),
    ("護手霜", "個人保養與衛浴", "臥室", "條", 365, "放置床頭陰涼處"),
    ("防曬", "個人保養與衛浴", "臥室", "瓶", 365, "陰涼處保存"),
    # 藥品與保健
    ("維他命", "藥品與保健", "藥箱", "瓶", 365, "請置於陰涼乾燥處並鎖緊瓶蓋"),
    ("維生素", "藥品與保健", "藥箱", "瓶", 365, "注意防潮密封保存"),
    ("益生菌", "藥品與保健", "藥箱", "盒", 365, "依包裝標示常溫或冷藏保存"),
    ("退熱貼", "藥品與保健", "藥箱", "盒", 730, "開封後鋁袋請折緊，也可冷藏增強涼感"),
    ("OK繃", "藥品與保健", "藥箱", "盒", None, "放置乾燥藥箱內"),
    ("紗布", "藥品與保健", "藥箱", "包", None, "注意無菌包裝是否破損"),
    ("感冒藥", "藥品與保健", "藥箱", "盒", 365, "留意包裝有效期限與用量說明"),
    # 其他居家物品
    ("面紙", "日用與清潔", "臥室", "包", None, "放置乾燥處即可"),
    ("除濕盒", "日用與清潔", "臥室", "個", None, "積水滿了請更換"),
    ("香氛", "其他居家物品", "臥室", "瓶", 365, "避免陽光直射高溫"),
    ("電池", "其他居家物品", "客廳", "排", None, "乾燥常溫存放，避免高溫潮濕"),
    ("驅塵撢", "其他居家物品", "客廳", "包", None, "收納於清潔櫃中"),
    ("燈泡", "其他居家物品", "常溫儲藏", "顆", None, "放置穩固盒中防碰撞"),
]

_CN_NUM_MAP = {
    "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


def _env_cloud_config() -> Optional[dict[str, str]]:
    """Optional server-side cloud override configured in .env or cloud host env vars."""
    backend = os.environ.get("AI_BACKEND", "").strip().lower()
    if backend == "builtin":
        return None

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    if backend == "gemini" or (not backend and gemini_key):
        if gemini_key:
            return {
                "provider": "gemini",
                "api_key": gemini_key,
                "model": os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
            }
    if backend == "openai" or (not backend and openai_key):
        if openai_key:
            return {
                "provider": "openai",
                "api_key": openai_key,
                "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
                "base_url": os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1",
            }
    return None


def _ollama_config() -> dict[str, str]:
    return {
        "base_url": (os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip() or "http://127.0.0.1:11434").rstrip("/"),
        "model": os.environ.get("OLLAMA_MODEL", "qwen2.5vl:3b").strip() or "qwen2.5vl:3b",
    }


async def _detect_ollama_model() -> Optional[str]:
    """Check if local Ollama daemon is running and return the preferred installed model name."""
    cfg = _ollama_config()
    preferred = cfg["model"]
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(f"{cfg['base_url']}/api/tags")
        if resp.status_code != 200:
            return None
        models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
        if not models:
            return None
        if preferred in models:
            return preferred
        # Match prefix e.g. qwen2.5vl:3b vs qwen2.5vl:latest
        pref_base = preferred.split(":")[0]
        for m in models:
            if m.startswith(pref_base):
                return m
        return models[0]
    except Exception:
        return None


async def get_engine_status() -> dict[str, Any]:
    """Return user-friendly status of the background AI engine with zero mention of API keys."""
    cloud = _env_cloud_config()
    if cloud:
        return {
            "ready": True,
            "mode": "cloud_env",
            "model": cloud["model"],
            "vision_supported": True,
            "label": "AI 拍照與文字已就緒",
            "detail": "可以直接拍發票、拍商品或打字記帳",
        }

    ollama_model = await _detect_ollama_model()
    if ollama_model:
        return {
            "ready": True,
            "mode": "ollama",
            "model": ollama_model,
            "vision_supported": True,
            "label": "本機 AI 已就緒",
            "detail": "可以直接拍發票、拍商品或打字記帳",
        }

    return {
        "ready": True,
        "mode": "builtin",
        "model": "builtin-tw-classifier",
        "vision_supported": False,
        "label": "文字分類已就緒",
        "detail": "可直接打字自動分類；如需拍照辨識請確認雲端設定",
    }


def _build_recognition_prompt(today_str: str, user_text: Optional[str], mode: str = "auto") -> str:
    cats = "、".join(CATEGORIES)
    locs = "、".join(STORAGE_LOCATIONS)
    text_section = f"\n使用者補充文字描述：「{user_text.strip()}」" if user_text and user_text.strip() else ""

    receipt_rules = ""
    if mode in ("receipt", "auto"):
        receipt_rules = (
            "\n【台灣發票／購物明細辨識規則（若圖片為電子發票、感熱紙或銷貨明細請務必遵守）】：\n"
            "- 自動略過非商品項目：發票號碼、統一編號、手機載具、折價／滿額折扣、點數折抵、小計、總計、營業稅、找零、刷卡授權碼、塑膠袋／購物袋。\n"
            "- 還原縮寫品名：將發票簡稱整理為易讀繁體中文品名（例如 `光泉鮮乳936` -> `光泉鮮乳`、`義美豆奶` -> `義美豆漿`）。\n"
            "- 正確讀取乘數與數量（如 `*2`、`x2`、`X 3`），並換算成 `quantity`。\n"
            "- 若發票上方印有購買日期（民國年如 `115/11/30` 請換算為西元 `2026-11-30`），填入 `receipt_date`；否則為 null。\n"
        )

    focus_hint = "台灣電子發票或購物明細" if mode == "receipt" else ("單一或多個居家／冰箱商品照片" if mode == "item" else "單一物品、採購戰利品或台灣發票明細")

    return (
        f"你是一位專業的台灣居家冰箱與日用品智慧庫存 AI 管家。今天日期是 {today_str}。\n"
        f"請辨識使用者提供的圖片（{focus_hint}）及／或文字描述，自動歸類每個物品並估算合理保存期限。\n"
        f"{receipt_rules}\n"
        f"【允許的分類 category（必須精確選用其一）】：{cats}\n"
        f"【允許的存放位置 storage_location（必須精確選用其一）】：{locs}\n\n"
        "請以純 JSON 格式回覆，結構必須完全符合：\n"
        "{\n"
        '  "receipt_date": "YYYY-MM-DD 或 null",\n'
        '  "items": [\n'
        "    {\n"
        '      "name": "繁體中文物品名稱（簡潔明確，例如：光泉鮮乳、洗碗精）",\n'
        '      "category": "上述11個分類之一",\n'
        f'      "storage_location": "上述{len(STORAGE_LOCATIONS)}個位置之一",\n'
        '      "quantity": 1,\n'
        '      "unit": "瓶/盒/包/顆/罐/袋/條/個",\n'
        '      "estimated_shelf_life_days": 7,\n'
        '      "suggested_expiry_date": "YYYY-MM-DD（若包裝可見有效日期請以包裝為準，否則依今天日期加上估算保存天數；日用品或難以判斷者可為 null）",\n'
        '      "expiry_source": "packaging 或 estimated",\n'
        '      "confidence": 0.92,\n'
        '      "storage_tip": "一句繁體中文保存建議或效期注意事項"\n'
        "    }\n"
        "  ],\n"
        '  "summary": "一句簡短繁體中文辨識總結"\n'
        "}\n"
        f"{text_section}"
    )


def _extract_json_payload(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise AIProviderError("AI 回傳內容為空，請稍後再試。")
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise AIProviderError("AI 回傳格式無法解析，請再試一次。")
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise AIProviderError(f"無法解析 AI JSON 回應：{exc}") from exc
    if not isinstance(data, dict):
        raise AIProviderError("AI 回傳結構不正確。")
    return data


def _normalize_recognized_items(data: dict[str, Any]) -> dict[str, Any]:
    raw_items = data.get("items") or []
    today = date.today()
    normalized: list[dict[str, Any]] = []

    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue

        cat = str(entry.get("category") or "其他居家物品").strip()
        if cat not in CATEGORIES:
            cat = "其他居家物品"

        loc = str(entry.get("storage_location") or "常溫儲藏").strip()
        if loc not in STORAGE_LOCATIONS:
            loc = "常溫儲藏"

        try:
            qty = float(entry.get("quantity") or 1)
            if qty <= 0:
                qty = 1.0
        except (TypeError, ValueError):
            qty = 1.0

        unit = str(entry.get("unit") or "個").strip()[:20] or "個"

        shelf_days: Optional[int] = None
        if entry.get("estimated_shelf_life_days") is not None:
            try:
                shelf_days = max(1, int(float(entry["estimated_shelf_life_days"])))
            except (TypeError, ValueError):
                shelf_days = None

        exp_date = entry.get("suggested_expiry_date")
        if exp_date:
            exp_str = str(exp_date).strip()[:10]
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", exp_str):
                exp_str = None
        else:
            exp_str = None

        exp_source = str(entry.get("expiry_source") or "estimated").strip()
        if exp_source not in ("packaging", "estimated"):
            exp_source = "estimated"

        if shelf_days is not None and (exp_str is None or exp_source == "estimated"):
            exp_str = (today + timedelta(days=shelf_days)).isoformat()

        try:
            conf = float(entry.get("confidence") or 0.85)
            conf = max(0.0, min(1.0, conf))
        except (TypeError, ValueError):
            conf = 0.85

        tip = str(entry.get("storage_tip") or "").strip() or None

        normalized.append(
            {
                "name": name,
                "category": cat,
                "storage_location": loc,
                "quantity": qty,
                "unit": unit,
                "estimated_shelf_life_days": shelf_days,
                "suggested_expiry_date": exp_str,
                "expiry_source": exp_source,
                "confidence": round(conf, 2),
                "storage_tip": tip,
            }
        )

    raw_receipt_date = data.get("receipt_date")
    receipt_date: Optional[str] = None
    if raw_receipt_date:
        rstr = str(raw_receipt_date).strip()[:10]
        if re.match(r"^\d{4}-\d{2}-\d{2}$", rstr):
            receipt_date = rstr

    return {
        "receipt_date": receipt_date,
        "items": normalized,
        "summary": str(data.get("summary") or f"共辨識出 {len(normalized)} 項物品。"),
    }


def builtin_recognize_text(text: str) -> dict[str, Any]:
    """Zero-dependency Traditional Chinese item recognizer & auto-categorizer."""
    cleaned = (text or "").strip()
    # Strip common lead-in phrases
    cleaned = re.sub(
        r"^(?:剛剛?|今天|昨天|我|我們)?(?:去|在)?[\u4e00-\u9fffA-Za-z0-9]{0,8}?(?:買了|購買了|買到|補貨了?|購入)\s*",
        "",
        cleaned,
    )
    chunks = [
        c.strip()
        for c in re.split(r"[、，,;；\n]+|\s*(?:還有|以及|跟|和|與)\s*", cleaned)
        if c and c.strip()
    ]

    today = date.today()
    items: list[dict[str, Any]] = []

    for chunk in chunks:
        qty = 1.0
        unit = ""
        name_part = chunk

        # Match trailing quantity + unit, e.g., "光泉全脂鮮乳 2 瓶" or "洗選雞蛋一盒"
        m = re.match(
            r"^(.*?)\s*([0-9]+(?:\.[0-9]+)?|[一二兩三四五六七八九十])\s*(瓶|盒|包|顆|罐|袋|條|串|組|排|把|根|片|支|捲|桶|個|箱|kg|g)?$",
            chunk,
            re.IGNORECASE,
        )
        if m and m.group(1).strip():
            raw_name = m.group(1).strip()
            raw_qty = m.group(2)
            raw_unit = m.group(3) or ""
            qty = float(_CN_NUM_MAP[raw_qty]) if raw_qty in _CN_NUM_MAP else float(raw_qty)
            if qty <= 0:
                qty = 1.0
            unit = raw_unit
            name_part = raw_name

        matched_rule = None
        for rule in _BUILTIN_RULES:
            if rule[0] in name_part:
                matched_rule = rule
                break

        if matched_rule:
            _, cat, loc, def_unit, shelf_days, tip = matched_rule
            final_unit = unit or def_unit
            conf = 0.88
        else:
            cat = "其他居家物品"
            loc = "常溫儲藏"
            final_unit = unit or "個"
            shelf_days = None
            tip = "已依文字自動建立品項，可依實際包裝調整效期"
            conf = 0.70

        exp_date = (today + timedelta(days=shelf_days)).isoformat() if shelf_days else None
        items.append(
            {
                "name": name_part,
                "category": cat,
                "storage_location": loc,
                "quantity": qty,
                "unit": final_unit,
                "estimated_shelf_life_days": shelf_days,
                "suggested_expiry_date": exp_date,
                "expiry_source": "estimated",
                "confidence": conf,
                "storage_tip": tip,
            }
        )

    return {
        "items": items,
        "summary": f"已透過內建智慧分類引擎辨識並歸類 {len(items)} 項物品。",
        "provider": "builtin",
        "model": "builtin-tw-classifier",
    }


def builtin_generate_advice(
    expiring_alerts: list[dict[str, Any]],
    habits: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate actionable Traditional Chinese shopping & waste-reduction advice without external calls."""
    lines: list[str] = []

    expired = [a for a in expiring_alerts if a["expiry_status"] == "expired"]
    urgent = [a for a in expiring_alerts if a["expiry_status"] in ("urgent", "warning")]
    if expired:
        names = "、".join(a["name"] for a in expired[:4])
        lines.append(f"1. 【立即檢查過期品】：{names} 已超過有效期限，建議先確認外觀氣味後妥善處理或標記消耗。")
    if urgent:
        names = "、".join(f"{a['name']}({a['expiry_label']})" for a in urgent[:4])
        lines.append(f"2. 【優先消耗防浪費】：{names} 即將到期，建議排入今明兩天的餐點或優先使用。")

    buy_now = [h["item_name"] for h in habits if h["recommendation"] == "recommend_buy"]
    buy_small = [h["item_name"] for h in habits if h["recommendation"] == "recommend_small_buy"]
    confirm = [h["item_name"] for h in habits if h["recommendation"] == "needs_confirmation"]

    if buy_now or buy_small:
        parts = []
        if buy_now:
            parts.append(f"建議購買：{'、'.join(buy_now[:5])}")
        if buy_small:
            parts.append(f"建議少量購買：{'、'.join(buy_small[:5])}")
        lines.append(f"{len(lines) + 1}. 【本次採買清單】：{'；'.join(parts)}。")

    if confirm:
        lines.append(
            f"{len(lines) + 1}. 【待確認品項】：{'、'.join(confirm[:4])} 目前消耗資訊不足，建議於「購買習慣與建議」確認實際剩餘量以提升預測準確度。"
        )

    if not lines:
        lines.append("目前家中庫存與效期狀態良好，暫無急迫過期品或待補貨項目！")

    return {
        "advice": "\n".join(lines),
        "provider": "builtin",
        "generated_at": date.today().isoformat(),
    }


async def _call_ollama(
    base_url: str,
    model: str,
    prompt: str,
    image_bytes: Optional[bytes] = None,
    expect_json: bool = True,
) -> str:
    msg: dict[str, Any] = {"role": "user", "content": prompt}
    if image_bytes:
        msg["images"] = [base64.b64encode(image_bytes).decode("ascii")]

    payload: dict[str, Any] = {
        "model": model,
        "messages": [msg],
        "stream": False,
        "options": {"temperature": 0.2},
    }
    if expect_json:
        payload["format"] = "json"

    async with httpx.AsyncClient(timeout=90.0) as client:
        try:
            resp = await client.post(f"{base_url}/api/chat", json=payload)
        except httpx.RequestError as exc:
            raise AIProviderError(f"本機 AI 引擎未回應：{exc}") from exc

    if resp.status_code >= 400:
        raise AIProviderError(f"本機 AI 引擎回傳錯誤（HTTP {resp.status_code}）：{resp.text[:240]}")

    data = resp.json()
    try:
        return data["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise AIProviderError("本機 AI 引擎回傳格式異常。") from exc


async def _call_gemini(
    api_key: str,
    model: str,
    prompt: str,
    image_bytes: Optional[bytes] = None,
    mime_type: Optional[str] = None,
    expect_json: bool = True,
) -> str:
    parts: list[dict[str, Any]] = [{"text": prompt}]
    if image_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": mime_type or "image/jpeg",
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            }
        )
    gen_config: dict[str, Any] = {"temperature": 0.2}
    if expect_json:
        gen_config["responseMimeType"] = "application/json"

    headers = {
        "x-goog-api-key": api_key.strip(),
        "Content-Type": "application/json",
    }
    candidates_to_try = [model]
    for fb in ("gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.0-flash"):
        if fb not in candidates_to_try:
            candidates_to_try.append(fb)

    resp = None
    async with httpx.AsyncClient(timeout=45.0) as client:
        for candidate_model in candidates_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent"
            resp = await client.post(
                url,
                headers=headers,
                json={"contents": [{"role": "user", "parts": parts}], "generationConfig": gen_config},
            )
            if resp.status_code != 404:
                break

    assert resp is not None
    if resp.status_code >= 400:
        raise AIProviderError(f"後台雲端 AI 呼叫失敗（HTTP {resp.status_code}）：{resp.text[:240]}")
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


async def _call_openai(
    api_key: str,
    model: str,
    base_url: str,
    prompt: str,
    image_bytes: Optional[bytes] = None,
    mime_type: Optional[str] = None,
    expect_json: bool = True,
) -> str:
    cleaned_base = base_url.rstrip("/")
    if image_bytes:
        data_uri = f"data:{mime_type or 'image/jpeg'};base64,{base64.b64encode(image_bytes).decode('ascii')}"
        user_content: Any = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": data_uri}},
        ]
    else:
        user_content = prompt

    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "messages": [{"role": "user", "content": user_content}],
    }
    if expect_json:
        payload["response_format"] = {"type": "json_object"}

    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(
            f"{cleaned_base}/chat/completions",
            json=payload,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
    if resp.status_code >= 400:
        raise AIProviderError(f"後台雲端 AI 呼叫失敗（HTTP {resp.status_code}）")
    return resp.json()["choices"][0]["message"]["content"]


async def recognize_items(
    image_bytes: Optional[bytes] = None,
    mime_type: Optional[str] = None,
    text: Optional[str] = None,
    mode: str = "auto",
) -> dict[str, Any]:
    """Recognize and categorize items using background AI (cloud .env -> local Ollama -> built-in fallback)."""
    if not image_bytes and not (text and text.strip()):
        raise ValueError("請上傳物品圖片或輸入文字描述。")

    prompt = _build_recognition_prompt(date.today().isoformat(), text, mode=mode)

    # 1. Optional server-side .env cloud backend
    cloud = _env_cloud_config()
    if cloud:
        if cloud["provider"] == "openai":
            raw = await _call_openai(
                api_key=cloud["api_key"],
                model=cloud["model"],
                base_url=cloud["base_url"],
                prompt=prompt,
                image_bytes=image_bytes,
                mime_type=mime_type,
                expect_json=True,
            )
        else:
            raw = await _call_gemini(
                api_key=cloud["api_key"],
                model=cloud["model"],
                prompt=prompt,
                image_bytes=image_bytes,
                mime_type=mime_type,
                expect_json=True,
            )
        res = _normalize_recognized_items(_extract_json_payload(raw))
        res["provider"] = cloud["provider"]
        res["model"] = cloud["model"]
        return res

    # 2. Default local background Ollama multimodal AI
    ollama_model = await _detect_ollama_model()
    if ollama_model:
        cfg = _ollama_config()
        try:
            raw = await _call_ollama(
                base_url=cfg["base_url"],
                model=ollama_model,
                prompt=prompt,
                image_bytes=image_bytes,
                expect_json=True,
            )
            res = _normalize_recognized_items(_extract_json_payload(raw))
            if res["items"]:
                res["provider"] = "ollama"
                res["model"] = ollama_model
                return res
        except AIProviderError:
            if not (text and text.strip()):
                raise

    # 3. Built-in zero-dependency Traditional Chinese fallback
    if text and text.strip():
        return builtin_recognize_text(text)

    raise AIProviderError(
        "目前後台視覺 AI 服務尚未啟動，無法直接辨識圖片。請執行 start.bat 啟動本機 AI，或先輸入簡短文字描述進行自動歸類。"
    )


async def generate_ai_advice(
    expiring_alerts: list[dict[str, Any]],
    habits: list[dict[str, Any]],
    focus: Optional[str] = None,
) -> dict[str, Any]:
    """Generate personalized Traditional Chinese advice via background AI or built-in fallback."""
    exp_lines = [
        f"- {a['name']}（{a['category']}，庫存 {a['quantity']}{a['unit']}，{a['expiry_label']}）"
        for a in expiring_alerts[:10]
    ]
    buy_lines = [
        f"- {h['item_name']}：[{h['recommendation_label']}] {h['reason']}"
        for h in habits
        if h["recommendation"] in ("recommend_buy", "recommend_small_buy", "needs_confirmation")
    ][:12]

    focus_line = f"\n使用者特別關注：{focus}" if focus else ""
    prompt = (
        f"今天是 {date.today().isoformat()}。請根據以下居家庫存與購買習慣資料，"
        "用繁體中文給出精簡實用的「今日採買與防浪費行動建議」（180字以內，條列3-4點即可）：\n\n"
        f"【即將過期／已過期物品】\n{chr(10).join(exp_lines) if exp_lines else '（無）'}\n\n"
        f"【購買頻率建議】\n{chr(10).join(buy_lines) if buy_lines else '（無）'}\n"
        f"{focus_line}"
    )

    cloud = _env_cloud_config()
    if cloud:
        try:
            if cloud["provider"] == "openai":
                txt = await _call_openai(
                    api_key=cloud["api_key"],
                    model=cloud["model"],
                    base_url=cloud["base_url"],
                    prompt=prompt,
                    expect_json=False,
                )
            else:
                txt = await _call_gemini(
                    api_key=cloud["api_key"],
                    model=cloud["model"],
                    prompt=prompt,
                    expect_json=False,
                )
            return {"advice": txt.strip(), "provider": cloud["provider"], "generated_at": date.today().isoformat()}
        except Exception:
            pass

    ollama_model = await _detect_ollama_model()
    if ollama_model:
        cfg = _ollama_config()
        try:
            txt = await _call_ollama(
                base_url=cfg["base_url"],
                model=ollama_model,
                prompt=prompt,
                expect_json=False,
            )
            if txt and txt.strip():
                return {"advice": txt.strip(), "provider": "ollama", "generated_at": date.today().isoformat()}
        except Exception:
            pass

    return builtin_generate_advice(expiring_alerts, habits)


def builtin_chat_answer(
    question: str,
    active_items: list[dict[str, Any]],
    expiring_alerts: list[dict[str, Any]],
    habits: list[dict[str, Any]],
) -> dict[str, Any]:
    """Answer inventory, expiry, and shopping habit questions offline with real user data."""
    q = (question or "").strip()
    ql = q.lower()

    # 1. Check if the question mentions any specific item in inventory or habits
    matched_items = [it for it in active_items if it["name"].lower() in ql or any(p in ql for p in re.split(r"[\s()（）]+", it["name"].lower()) if len(p) >= 2)]
    matched_habits = [h for h in habits if h["item_name"].lower() in ql or any(p in ql for p in re.split(r"[\s()（）]+", h["item_name"].lower()) if len(p) >= 2)]
    if matched_items or matched_habits:
        parts: list[str] = []
        seen = set()
        for h in matched_habits[:4]:
            seen.add(h["item_name"])
            cycle_str = f"約每 {h['blended_cycle_days']} 天買一次" if h["blended_cycle_days"] else "週期尚待建立"
            parts.append(
                f"• {h['item_name']}：庫存 {h['current_stock']} {h['unit']}（{cycle_str}）→ 【{h['recommendation_label']}】\n  原因：{h['reason']}"
            )
        for it in matched_items[:4]:
            if it["name"] not in seen:
                parts.append(
                    f"• {it['name']}：目前庫存 {it['quantity']} {it['unit']}（存放於{it['storage_location']}，效期：{it['expiry_label']}）"
                )
        return {"reply": "\n".join(parts), "provider": "builtin", "model": "builtin-tw-assistant"}

    # 2. Expiry / recipe / urgent questions
    if any(kw in q for kw in ("過期", "到期", "快壞", "食譜", "料理", "煮", "晚餐", "早餐")):
        if not expiring_alerts:
            return {
                "reply": "目前家中沒有已過期或即將過期的物品！如果您想規劃餐點，庫存裡有：" +
                ("、".join(f"{it['name']}({it['quantity']}{it['unit']})" for it in active_items[:8]) or "（尚無在庫物品）"),
                "provider": "builtin",
                "model": "builtin-tw-assistant",
            }
        lines = [f"目前共有 {len(expiring_alerts)} 項效期警示物品，建議優先處理："]
        for a in expiring_alerts[:8]:
            lines.append(f"• {a['name']}（{a['storage_location']}，剩 {a['quantity']}{a['unit']}）－ {a['expiry_label']}")
        return {"reply": "\n".join(lines), "provider": "builtin", "model": "builtin-tw-assistant"}

    # 3. Shopping / restock / confirmation questions
    if any(kw in q for kw in ("買", "補貨", "採買", "清單", "缺", "確認", "習慣", "頻率")):
        buy = [h for h in habits if h["recommendation"] == "recommend_buy"]
        small = [h for h in habits if h["recommendation"] == "recommend_small_buy"]
        confirm = [h for h in habits if h["recommendation"] == "needs_confirmation"]
        lines: list[str] = []
        if buy:
            lines.append("【建議購買】：" + "、".join(h["item_name"] for h in buy[:8]))
        if small:
            lines.append("【建議少量購買】：" + "、".join(h["item_name"] for h in small[:8]))
        if confirm:
            lines.append("【請使用者確認（資訊不足）】：" + "、".join(h["item_name"] for h in confirm[:8]))
        if not lines:
            lines.append("目前所有品項庫存都充足，暫時不需購買！")
        return {"reply": "\n".join(lines), "provider": "builtin", "model": "builtin-tw-assistant"}

    # 4. General inventory overview
    inv_preview = "、".join(f"{it['name']}({it['quantity']}{it['unit']})" for it in active_items[:10])
    buy_cnt = sum(1 for h in habits if h["recommendation"] in ("recommend_buy", "recommend_small_buy"))
    reply = (
        f"目前共有 {len(active_items)} 項在庫物品、{len(expiring_alerts)} 項效期提醒、{buy_cnt} 項建議補貨。\n"
        + (f"主要庫存：{inv_preview}" if inv_preview else "目前尚未建立在庫物品，您可以先匯入初始資料或拍照／輸入物品入庫。")
    )
    return {"reply": reply, "provider": "builtin", "model": "builtin-tw-assistant"}


async def chat_with_inventory(
    question: str,
    active_items: list[dict[str, Any]],
    expiring_alerts: list[dict[str, Any]],
    habits: list[dict[str, Any]],
    history: Optional[list[dict[str, str]]] = None,
) -> dict[str, Any]:
    """Answer user questions grounded in their real-time inventory, expiry alerts, and habits."""
    inv_lines = [
        f"- {it['name']}（{it['category']} / {it['storage_location']} / 庫存 {it['quantity']}{it['unit']} / {it['expiry_label']}）"
        for it in active_items[:35]
    ]
    exp_lines = [
        f"- {a['name']}（{a['expiry_label']}，庫存 {a['quantity']}{a['unit']}）"
        for a in expiring_alerts[:15]
    ]
    hab_lines = [
        f"- {h['item_name']}：[{h['recommendation_label']}] 庫存 {h['current_stock']}{h['unit']}，週期 {h['blended_cycle_days'] or '未定'} 天（{h['reason']}）"
        for h in habits[:25]
    ]

    conv_lines = []
    for msg in (history or [])[-6:]:
        speaker = "使用者" if msg.get("role") == "user" else "AI管家"
        conv_lines.append(f"{speaker}：{msg.get('content', '')}")
    conv_section = f"\n【近期對話紀錄】\n{chr(10).join(conv_lines)}\n" if conv_lines else ""

    prompt = (
        f"你是「智庫管家 AI」，請根據以下這位使用者最新的居家庫存、效期警示與購買習慣資料，"
        f"用親切簡潔的繁體中文回答使用者的問題（今天日期 {date.today().isoformat()}）。"
        "請直接根據資料回答，不要捏造不存在的庫存品項。\n\n"
        f"【目前在庫物品（共 {len(active_items)} 項）】\n{chr(10).join(inv_lines) if inv_lines else '（尚無在庫物品）'}\n\n"
        f"【效期警示】\n{chr(10).join(exp_lines) if exp_lines else '（無）'}\n\n"
        f"【購買習慣與四種建議】\n{chr(10).join(hab_lines) if hab_lines else '（無）'}\n"
        f"{conv_section}"
        f"\n【使用者提問】\n{question.strip()}"
    )

    cloud = _env_cloud_config()
    if cloud:
        try:
            if cloud["provider"] == "openai":
                txt = await _call_openai(
                    api_key=cloud["api_key"],
                    model=cloud["model"],
                    base_url=cloud["base_url"],
                    prompt=prompt,
                    expect_json=False,
                )
            else:
                txt = await _call_gemini(
                    api_key=cloud["api_key"],
                    model=cloud["model"],
                    prompt=prompt,
                    expect_json=False,
                )
            if txt and txt.strip():
                return {"reply": txt.strip(), "provider": cloud["provider"], "model": cloud["model"]}
        except Exception:
            pass

    ollama_model = await _detect_ollama_model()
    if ollama_model:
        cfg = _ollama_config()
        try:
            txt = await _call_ollama(
                base_url=cfg["base_url"],
                model=ollama_model,
                prompt=prompt,
                expect_json=False,
            )
            if txt and txt.strip():
                return {"reply": txt.strip(), "provider": "ollama", "model": ollama_model}
        except Exception:
            pass

    return builtin_chat_answer(question, active_items, expiring_alerts, habits)
