"""Domain constants and Pydantic models for SmartInventoryAI."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

CATEGORIES: list[str] = [
    "生鮮蔬果",
    "乳製品與蛋",
    "肉類與海鮮",
    "冷凍食品",
    "飲品與茶水",
    "調味與乾貨",
    "零食與烘焙",
    "日用與清潔",
    "個人保養與衛浴",
    "藥品與保健",
    "其他居家物品",
]

STORAGE_LOCATIONS: list[str] = [
    "冷藏",
    "冷凍",
    "常溫儲藏",
    "廚房",
    "浴室",
    "客廳",
    "臥室",
    "藥箱",
]

RECOMMENDATION_LABELS: dict[str, str] = {
    "no_need_to_buy": "暫時不需購買",
    "recommend_small_buy": "建議少量購買",
    "recommend_buy": "建議購買",
    "needs_confirmation": "請使用者確認",
}

RecommendationCode = Literal[
    "no_need_to_buy",
    "recommend_small_buy",
    "recommend_buy",
    "needs_confirmation",
]


class ItemCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="其他居家物品")
    storage_location: str = Field(default="常溫儲藏")
    quantity: float = Field(default=1.0, ge=0)
    unit: str = Field(default="個", max_length=24)
    purchase_date: Optional[str] = None
    expiry_date: Optional[str] = None
    status: Literal["active", "consumed", "discarded"] = "active"
    ai_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    ai_notes: Optional[str] = None
    image_url: Optional[str] = None
    record_purchase_history: bool = True
    history_source: Literal["initial", "usage"] = "usage"
    explicit_cycle_days: Optional[float] = Field(default=None, gt=0)


class ItemUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    category: Optional[str] = None
    storage_location: Optional[str] = None
    quantity: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = Field(default=None, max_length=24)
    purchase_date: Optional[str] = None
    expiry_date: Optional[str] = None
    status: Optional[Literal["active", "consumed", "discarded"]] = None
    ai_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    ai_notes: Optional[str] = None
    image_url: Optional[str] = None


class ItemOut(BaseModel):
    id: int
    name: str
    normalized_name: str
    category: str
    storage_location: str
    quantity: float
    unit: str
    purchase_date: Optional[str] = None
    expiry_date: Optional[str] = None
    status: str
    ai_confidence: Optional[float] = None
    ai_notes: Optional[str] = None
    image_url: Optional[str] = None
    created_at: str
    updated_at: str
    days_left: Optional[int] = None
    expiry_status: str = "unknown"
    expiry_label: str = "未設效期"


class ConsumeRequest(BaseModel):
    amount: Optional[float] = Field(default=None, gt=0)
    consumed_date: Optional[str] = None
    discard: bool = False


class RestockRequest(BaseModel):
    quantity: float = Field(default=1.0, gt=0)
    purchase_date: Optional[str] = None
    expiry_date: Optional[str] = None
    storage_location: Optional[str] = None
    notes: Optional[str] = None


class PurchaseRecordCreate(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=120)
    category: Optional[str] = None
    quantity: float = Field(default=1.0, gt=0)
    unit: str = Field(default="個", max_length=24)
    purchase_date: str
    consumed_date: Optional[str] = None
    source: Literal["initial", "usage"] = "usage"
    explicit_cycle_days: Optional[float] = Field(default=None, gt=0)
    notes: Optional[str] = None


class PurchaseRecordOut(BaseModel):
    id: int
    item_name: str
    normalized_name: str
    category: Optional[str] = None
    quantity: float
    unit: str
    purchase_date: str
    consumed_date: Optional[str] = None
    source: str
    explicit_cycle_days: Optional[float] = None
    notes: Optional[str] = None
    created_at: str


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=40)
    remember_me: bool = True


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)
    remember_me: bool = True


class GoogleLoginRequest(BaseModel):
    credential: str = Field(..., min_length=10)
    remember_me: bool = True


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    email: Optional[str] = None
    avatar_url: Optional[str] = None
    auth_provider: str = "local"
    expiry_warn_days: int
    expiry_urgent_days: int


class SettingsUpdate(BaseModel):
    expiry_warn_days: Optional[int] = Field(default=None, ge=1, le=60)
    expiry_urgent_days: Optional[int] = Field(default=None, ge=0, le=30)
    email_reminders_enabled: Optional[bool] = None
    reminder_email: Optional[str] = Field(default=None, max_length=120)
    reminder_time: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    monthly_report_enabled: Optional[bool] = None
    monthly_report_day: Optional[int] = Field(default=None, ge=1, le=28)


class TestEmailRequest(BaseModel):
    kind: Literal["daily", "monthly"] = "daily"


class SettingsOut(BaseModel):
    expiry_warn_days: int
    expiry_urgent_days: int
    email_reminders_enabled: bool = False
    reminder_email: str = ""
    reminder_time: str = "09:00"
    monthly_report_enabled: bool = False
    monthly_report_day: int = 1
    ai_engine: dict[str, Any]
    email_service: dict[str, Any] = Field(default_factory=dict)


class HabitSummaryOut(BaseModel):
    item_name: str
    normalized_name: str
    category: str
    recommendation: RecommendationCode
    recommendation_label: str
    reason: str
    initial_cycle_days: Optional[float] = None
    usage_cycle_days: Optional[float] = None
    blended_cycle_days: Optional[float] = None
    usage_weight: float = 0.0
    current_stock: float = 0.0
    unit: str = "個"
    avg_purchase_qty: float = 1.0
    last_purchase_date: Optional[str] = None
    days_since_last_purchase: Optional[int] = None
    estimated_next_purchase_date: Optional[str] = None
    days_until_next_purchase: Optional[int] = None
    cycle_progress: Optional[float] = None
    total_records: int = 0
    initial_record_count: int = 0
    usage_record_count: int = 0
    expiring_soon_qty: float = 0.0
    urgent_expiring_qty: float = 0.0
    data_confidence: Literal["high", "medium", "low"] = "low"


class HabitConfirmRequest(BaseModel):
    normalized_name: str = Field(..., min_length=1)
    action: Literal["confirm_stock", "mark_consumed", "set_cycle"]
    actual_stock: Optional[float] = Field(default=None, ge=0)
    explicit_cycle_days: Optional[float] = Field(default=None, gt=0)
    consumed_date: Optional[str] = None
    notes: Optional[str] = None


class ImportCommitRequest(BaseModel):
    preview_token: str
    mapping: dict[str, str]
    source: Literal["initial", "usage"] = "initial"
    sync_to_inventory: bool = True
    records: Optional[list[dict[str, Any]]] = None


class RecognizedItemOut(BaseModel):
    name: str
    category: str
    storage_location: str
    quantity: float = 1.0
    unit: str = "個"
    estimated_shelf_life_days: Optional[int] = None
    suggested_expiry_date: Optional[str] = None
    expiry_source: str = "estimated"
    confidence: float = 0.85
    storage_tip: Optional[str] = None


class TextRecognizeRequest(BaseModel):
    text: str = Field(..., min_length=1)


class AIAdviceRequest(BaseModel):
    focus: Optional[str] = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class AIChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    history: list[ChatMessage] = Field(default_factory=list)


class SnoozeAlertRequest(BaseModel):
    alert_key: str
    days: int = Field(default=1, ge=1, le=30)
