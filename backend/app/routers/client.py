"""Mijoz tizimlari uchun API -- SMS yuborish va holatini tekshirish."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import queue_service, schemas
from ..db import get_db
from ..models import ApiKey, Message, MessageStatus
from ..security import require_api_key

router = APIRouter(prefix="/api/v1/sms", tags=["sms"])


def _create_one(db: Session, key: ApiKey, req: schemas.SendRequest) -> Message:
    if req.client_ref:
        existing = db.scalar(
            select(Message).where(
                Message.api_key_id == key.id,
                Message.client_ref == req.client_ref,
            )
        )
        if existing is not None:
            return existing  # idempotent: takroriy so'rov yangi SMS yaratmaydi

    msg = Message(
        uid=str(uuid.uuid4()),
        phone=req.phone,
        text=req.text,
        client_ref=req.client_ref,
        api_key_id=key.id,
        status=MessageStatus.PENDING.value,
    )
    db.add(msg)
    return msg


def _check_quota(db: Session, key: ApiKey, count: int) -> None:
    used = queue_service.key_created_last_hour(db, key.id)
    if used + count > key.rate_limit_per_hour:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"soatlik limit tugadi ({used}/{key.rate_limit_per_hour}). "
            f"So'ralgan: {count} ta",
        )


@router.post("", response_model=schemas.MessageOut, status_code=status.HTTP_202_ACCEPTED)
def send_sms(
    req: schemas.SendRequest,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_api_key),
):
    """Bitta SMS'ni navbatga qo'yadi. Javob darhol qaytadi (asinxron)."""
    _check_quota(db, key, 1)
    msg = _create_one(db, key, req)
    db.commit()
    db.refresh(msg)
    return msg


@router.post("/bulk", response_model=schemas.BulkSendResponse,
             status_code=status.HTTP_202_ACCEPTED)
def send_bulk(
    req: schemas.BulkSendRequest,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_api_key),
):
    """Bir nechta SMS'ni bitta so'rovda navbatga qo'yadi."""
    _check_quota(db, key, len(req.messages))
    created = [_create_one(db, key, m) for m in req.messages]
    db.commit()
    for msg in created:
        db.refresh(msg)
    return schemas.BulkSendResponse(accepted=len(created), messages=created)


@router.get("/{uid}", response_model=schemas.MessageOut)
def get_status(
    uid: str,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_api_key),
):
    msg = db.scalar(
        select(Message).where(Message.uid == uid, Message.api_key_id == key.id)
    )
    if msg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "xabar topilmadi")
    return msg


@router.get("", response_model=list[schemas.MessageOut])
def list_messages(
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_api_key),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = select(Message).where(Message.api_key_id == key.id)
    if status_filter:
        stmt = stmt.where(Message.status == status_filter)
    stmt = stmt.order_by(Message.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


@router.delete("/{uid}", response_model=schemas.MessageOut)
def cancel_message(
    uid: str,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_api_key),
):
    """Hali yuborilmagan xabarni bekor qiladi."""
    msg = db.scalar(
        select(Message).where(Message.uid == uid, Message.api_key_id == key.id)
    )
    if msg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "xabar topilmadi")
    if msg.status != MessageStatus.PENDING.value:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"faqat 'pending' holatdagi xabarni bekor qilish mumkin "
            f"(hozirgi holat: {msg.status})",
        )
    msg.status = MessageStatus.CANCELED.value
    db.commit()
    db.refresh(msg)
    return msg
