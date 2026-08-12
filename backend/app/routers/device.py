"""Telefon (APK) uchun API -- navbatdan xabar olish va hisobot berish."""

import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import queue_service, schemas
from ..config import settings
from ..db import get_db
from ..models import Device
from ..security import require_device

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/device", tags=["device"])

# Telefon shu oraliqda so'rov yuboradi. Server qiymatni javobda qaytaradi,
# ya'ni ilovani qayta o'rnatmasdan tezlikni o'zgartirish mumkin.
POLL_INTERVAL_SECONDS = 10


@router.get("/poll", response_model=schemas.PollResponse)
def poll(
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
    max: int = Query(default=5, ge=1, le=settings.max_poll_batch),
):
    """Yuborilishi kerak bo'lgan xabarlarni qaytaradi va ularni band qiladi."""
    queue_service.requeue_stale(db)
    messages = queue_service.claim_messages(db, device, max)

    if messages:
        log.info("qurilma %s: %d ta xabar oldi", device.name, len(messages))

    return schemas.PollResponse(
        messages=[schemas.PolledMessage.model_validate(m) for m in messages],
        poll_interval_seconds=POLL_INTERVAL_SECONDS,
    )


@router.post("/report")
def report(
    req: schemas.ReportRequest,
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
):
    """Yuborish natijasini bildiradi. Bir nechta hisobotni birga yuborsa bo'ladi."""
    accepted, unknown = 0, []

    for item in req.reports:
        if queue_service.apply_report(db, device, item.uid, item.status, item.error):
            accepted += 1
        else:
            unknown.append(item.uid)

    if unknown:
        log.warning("qurilma %s: noma'lum uid'lar %s", device.name, unknown)

    return {"accepted": accepted, "unknown": unknown}


@router.post("/heartbeat", response_model=schemas.DeviceInfo)
def heartbeat(
    req: schemas.HeartbeatRequest,
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
):
    """Qurilma tirikligini va batareya holatini bildiradi."""
    if req.battery_level is not None:
        device.battery_level = req.battery_level
    if req.app_version is not None:
        device.app_version = req.app_version
    db.commit()

    return schemas.DeviceInfo(
        name=device.name,
        rate_limit_per_hour=device.rate_limit_per_hour,
        sent_last_hour=queue_service.device_sent_last_hour(db, device.id),
        poll_interval_seconds=POLL_INTERVAL_SECONDS,
    )
