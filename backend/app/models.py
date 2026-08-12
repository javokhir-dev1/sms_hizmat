import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Vaqtni har doim UTC'da saqlaydi va UTC'da qaytaradi.

    SQLite vaqt zonasini saqlamaydi, shuning uchun aware/naive aralashib
    ketsa taqqoslash jimgina noto'g'ri ishlaydi (limit va requeue buziladi).
    Bu tur yozishda UTC'ga o'tkazib tzinfo'ni olib tashlaydi, o'qishda
    esa qaytadan UTC biriktiradi.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


class MessageStatus(str, enum.Enum):
    PENDING = "pending"      # navbatda, hech kim olmagan
    CLAIMED = "claimed"      # telefon olgan, yuborilmoqda
    SENT = "sent"            # operatorga topshirildi
    DELIVERED = "delivered"  # yetkazildi (delivery report)
    FAILED = "failed"        # barcha urinishlar muvaffaqiyatsiz
    CANCELED = "canceled"    # foydalanuvchi bekor qildi


TERMINAL_STATUSES = {
    MessageStatus.DELIVERED,
    MessageStatus.FAILED,
    MessageStatus.CANCELED,
}


class ApiKey(Base):
    """Mijoz tizimlari uchun kalit -- SMS yuborish huquqini beradi."""

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    key_prefix: Mapped[str] = mapped_column(String(12))  # UI'da ko'rsatish uchun
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    rate_limit_per_hour: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    messages: Mapped[list["Message"]] = relationship(back_populates="api_key")


class Device(Base):
    """SMS yuboruvchi telefon."""

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    token_prefix: Mapped[str] = mapped_column(String(12))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Operator SIM'ni bloklamasligi uchun qurilma bo'yicha limit.
    rate_limit_per_hour: Mapped[int] = mapped_column(Integer, default=60)

    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    battery_level: Mapped[int | None] = mapped_column(Integer)
    app_version: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    messages: Mapped[list["Message"]] = relationship(back_populates="device")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(36), unique=True, index=True)

    phone: Mapped[str] = mapped_column(String(20), index=True)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default=MessageStatus.PENDING.value)

    api_key_id: Mapped[int] = mapped_column(ForeignKey("api_keys.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))

    # Mijoz tomonidagi ID -- takroriy so'rovlarni (idempotency) aniqlash uchun.
    client_ref: Mapped[str | None] = mapped_column(String(64), index=True)

    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(255))

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, index=True
    )
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    api_key: Mapped["ApiKey"] = relationship(back_populates="messages")
    device: Mapped["Device | None"] = relationship(back_populates="messages")


# Navbatdan olish so'rovi eng ko'p ishlaydigan so'rov -- shuning uchun indeks.
Index("ix_messages_status_created", Message.status, Message.created_at)
Index("ix_messages_key_ref", Message.api_key_id, Message.client_ref, unique=True)
