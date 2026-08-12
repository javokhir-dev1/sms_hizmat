"""Navbat mantig'i: xabarni band qilish, hisobot, eskirganlarni qaytarish."""

import logging
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .config import settings
from .models import Device, Message, MessageStatus, utcnow

log = logging.getLogger(__name__)


def _one_hour_ago():
    return utcnow() - timedelta(hours=1)


def device_sent_last_hour(db: Session, device_id: int) -> int:
    """Qurilma oxirgi soatda nechta xabarni yuborishga olgan.

    Operator SIM'ni bloklamasligi uchun -- bu yerda muhimi yuborish vaqti.
    """
    return db.scalar(
        select(func.count(Message.id)).where(
            Message.device_id == device_id,
            Message.claimed_at >= _one_hour_ago(),
        )
    ) or 0


def key_created_last_hour(db: Session, api_key_id: int) -> int:
    """API kalit oxirgi soatda nechta xabar yaratgan (bekor qilinganlarsiz)."""
    return db.scalar(
        select(func.count(Message.id)).where(
            Message.api_key_id == api_key_id,
            Message.created_at >= _one_hour_ago(),
            Message.status != MessageStatus.CANCELED.value,
        )
    ) or 0


def requeue_stale(db: Session) -> int:
    """Telefon olgan-u, hisobot bermagan xabarlarni navbatga qaytaradi.

    Telefon internetdan uzilsa yoki ilova o'lsa shu holat yuzaga keladi.
    """
    deadline = utcnow() - timedelta(seconds=settings.claim_timeout_seconds)

    stale = db.scalars(
        select(Message).where(
            Message.status == MessageStatus.CLAIMED.value,
            Message.claimed_at < deadline,
        )
    ).all()

    for msg in stale:
        if msg.attempts >= settings.max_attempts:
            msg.status = MessageStatus.FAILED.value
            msg.error = f"{msg.attempts} urinishdan keyin javob kelmadi"
        else:
            msg.status = MessageStatus.PENDING.value
            msg.device_id = None
            msg.claimed_at = None

    if stale:
        db.commit()
        log.info("qayta navbatga qo'yildi: %d ta xabar", len(stale))
    return len(stale)


def claim_messages(db: Session, device: Device, limit: int) -> list[Message]:
    """Qurilma uchun xabarlarni atomik ravishda band qiladi.

    Ikki telefon bir vaqtda poll qilsa, bir xil xabarni olmasligi kerak --
    shuning uchun UPDATE ... WHERE status='pending' shartini ishlatamiz va
    nechta qator o'zgarganini tekshiramiz.
    """
    limit = max(0, min(limit, settings.max_poll_batch))
    if limit == 0:
        return []

    quota = device.rate_limit_per_hour - device_sent_last_hour(db, device.id)
    if quota <= 0:
        log.warning("qurilma %s soatlik limitga yetdi", device.name)
        return []
    limit = min(limit, quota)

    now = utcnow()
    claimed: list[Message] = []

    for _ in range(limit):
        candidate = db.scalar(
            select(Message.id)
            .where(Message.status == MessageStatus.PENDING.value)
            .order_by(Message.created_at)
            .limit(1)
        )
        if candidate is None:
            break

        result = db.execute(
            update(Message)
            .where(
                Message.id == candidate,
                Message.status == MessageStatus.PENDING.value,  # poyga himoyasi
            )
            .values(
                status=MessageStatus.CLAIMED.value,
                device_id=device.id,
                claimed_at=now,
                attempts=Message.attempts + 1,
            )
        )
        if result.rowcount == 1:
            claimed.append(db.get(Message, candidate))

    db.commit()
    for msg in claimed:
        db.refresh(msg)
    return claimed


def apply_report(db: Session, device: Device, uid: str, status: str,
                 error: str | None) -> bool:
    """Telefondan kelgan hisobotni qo'llaydi. Xabar topilmasa False."""
    msg = db.scalar(select(Message).where(Message.uid == uid))
    if msg is None:
        return False

    # Boshqa qurilmaning xabari haqida hisobot qabul qilmaymiz.
    if msg.device_id is not None and msg.device_id != device.id:
        log.warning("qurilma %s begona xabar %s haqida hisobot berdi", device.name, uid)
        return False

    now = utcnow()

    if status == "sent":
        # "delivered" allaqachon kelgan bo'lsa, orqaga qaytarmaymiz.
        if msg.status != MessageStatus.DELIVERED.value:
            msg.status = MessageStatus.SENT.value
            msg.sent_at = msg.sent_at or now

    elif status == "delivered":
        msg.status = MessageStatus.DELIVERED.value
        msg.sent_at = msg.sent_at or now
        msg.delivered_at = now
        msg.error = None

    elif status == "failed":
        if msg.attempts >= settings.max_attempts:
            msg.status = MessageStatus.FAILED.value
            msg.error = error or "noma'lum xato"
        else:
            # Qayta urinib ko'rish uchun navbatga qaytaramiz.
            msg.status = MessageStatus.PENDING.value
            msg.device_id = None
            msg.claimed_at = None
            msg.error = error

    db.commit()
    return True
