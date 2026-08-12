import hashlib
import secrets

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import ApiKey, Device, utcnow

CLIENT_PREFIX = "sk_"
DEVICE_PREFIX = "dv_"


def generate_token(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "ApiKey"},
    )


def require_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> ApiKey:
    if not x_api_key:
        raise _unauthorized("X-API-Key sarlavhasi yo'q")

    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(x_api_key)))
    if key is None:
        raise _unauthorized("API kalit noto'g'ri")
    if not key.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "API kalit o'chirilgan")
    return key


def require_device(
    x_device_token: str | None = Header(default=None, alias="X-Device-Token"),
    db: Session = Depends(get_db),
) -> Device:
    if not x_device_token:
        raise _unauthorized("X-Device-Token sarlavhasi yo'q")

    device = db.scalar(
        select(Device).where(Device.token_hash == hash_token(x_device_token))
    )
    if device is None:
        raise _unauthorized("Qurilma tokeni noto'g'ri")
    if not device.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Qurilma o'chirilgan")

    device.last_seen_at = utcnow()
    db.commit()
    return device
