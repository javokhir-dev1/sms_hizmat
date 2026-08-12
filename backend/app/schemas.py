import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

# E.164: ixtiyoriy "+", keyin 8-15 raqam. O'zbekiston: +998901234567
PHONE_RE = re.compile(r"^\+?[1-9]\d{7,14}$")

# GSM-7 bo'lmagan (kirill/emoji) matn UCS-2'da yuboriladi: 1 SMS = 70 belgi.
# 5 qismli xabar chegarasi -- bundan ortig'i deyarli har doim xato.
MAX_TEXT_LEN = 800


def normalize_phone(value: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", value)
    if not cleaned.startswith("+"):
        cleaned = "+" + cleaned
    if not PHONE_RE.match(cleaned):
        raise ValueError(f"telefon raqami noto'g'ri formatda: {value!r}")
    return cleaned


class SendRequest(BaseModel):
    phone: str = Field(description="E.164 formatda, masalan +998901234567")
    text: str = Field(min_length=1, max_length=MAX_TEXT_LEN)
    client_ref: str | None = Field(
        default=None,
        max_length=64,
        description="Mijoz tomonidagi unikal ID. Takroriy so'rov yuborilsa, "
        "yangi SMS yaratilmaydi -- mavjudi qaytariladi.",
    )

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v: str) -> str:
        return normalize_phone(v)

    @field_validator("text")
    @classmethod
    def _strip_text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("matn bo'sh bo'lishi mumkin emas")
        return v


class BulkSendRequest(BaseModel):
    messages: list[SendRequest] = Field(min_length=1, max_length=100)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    uid: str
    phone: str
    text: str
    status: str
    client_ref: str | None
    attempts: int
    error: str | None
    created_at: datetime
    sent_at: datetime | None
    delivered_at: datetime | None


class BulkSendResponse(BaseModel):
    accepted: int
    messages: list[MessageOut]


# --- Qurilma (telefon) tomoni ---


class PolledMessage(BaseModel):
    """Telefonga yuboriladigan minimal ma'lumot."""

    model_config = ConfigDict(from_attributes=True)

    uid: str
    phone: str
    text: str


class PollResponse(BaseModel):
    messages: list[PolledMessage]
    poll_interval_seconds: int


class StatusReport(BaseModel):
    uid: str
    status: str = Field(description="sent | delivered | failed")
    error: str | None = Field(default=None, max_length=255)

    @field_validator("status")
    @classmethod
    def _check_status(cls, v: str) -> str:
        allowed = {"sent", "delivered", "failed"}
        if v not in allowed:
            raise ValueError(f"status {allowed} dan biri bo'lishi kerak")
        return v


class ReportRequest(BaseModel):
    reports: list[StatusReport] = Field(min_length=1, max_length=100)


class HeartbeatRequest(BaseModel):
    battery_level: int | None = Field(default=None, ge=0, le=100)
    app_version: str | None = Field(default=None, max_length=32)


class DeviceInfo(BaseModel):
    name: str
    rate_limit_per_hour: int
    sent_last_hour: int
    poll_interval_seconds: int
