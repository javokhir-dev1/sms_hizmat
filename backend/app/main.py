import logging
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Depends, FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db, init_db
from .models import Device, Message, MessageStatus, utcnow
from .routers import client, device

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("sms_gateway")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    log.info("baza tayyor: %s", settings.database_url)
    yield


app = FastAPI(
    title="SMS Gateway API",
    description=(
        "Android telefon orqali SMS yuboruvchi shlyuz.\n\n"
        "- Mijoz tizimlari `X-API-Key` bilan `/api/v1/sms` ga so'rov yuboradi.\n"
        "- Telefondagi ilova `X-Device-Token` bilan `/api/v1/device/poll` ni so'raydi."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(client.router)
app.include_router(device.router)


@app.get("/health", tags=["service"])
def health(db: Session = Depends(get_db)):
    """Servis va qurilmalar holati -- monitoring uchun."""
    online_since = utcnow() - timedelta(seconds=settings.device_offline_after_seconds)

    counts = dict(
        db.execute(
            select(Message.status, func.count(Message.id)).group_by(Message.status)
        ).all()
    )
    devices_online = db.scalar(
        select(func.count(Device.id)).where(
            Device.is_active.is_(True), Device.last_seen_at >= online_since
        )
    )
    devices_total = db.scalar(select(func.count(Device.id)))

    pending = counts.get(MessageStatus.PENDING.value, 0)
    return {
        "status": "ok" if devices_online else "degraded",
        "detail": None if devices_online else "birorta ham qurilma onlayn emas",
        "queue": {
            "pending": pending,
            "claimed": counts.get(MessageStatus.CLAIMED.value, 0),
            "sent": counts.get(MessageStatus.SENT.value, 0),
            "delivered": counts.get(MessageStatus.DELIVERED.value, 0),
            "failed": counts.get(MessageStatus.FAILED.value, 0),
        },
        "devices": {"online": devices_online, "total": devices_total},
    }
