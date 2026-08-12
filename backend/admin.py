#!/usr/bin/env python3
"""API kalit va qurilma tokenlarini boshqarish uchun CLI.

Misollar:
    python admin.py key-add "Mening ilovam" --limit 500
    python admin.py device-add "Samsung A12" --limit 60
    python admin.py list
    python admin.py disable key 3
"""

import argparse
import sys

from sqlalchemy import select

from app.db import SessionLocal, init_db
from app.models import ApiKey, Device, Message
from app.security import (
    CLIENT_PREFIX,
    DEVICE_PREFIX,
    generate_token,
    hash_token,
)


def _print_new_token(label: str, token: str) -> None:
    print(f"\n  {label} yaratildi.")
    print("  " + "-" * 62)
    print(f"  {token}")
    print("  " + "-" * 62)
    print("  DIQQAT: token faqat shu yerda ko'rsatiladi, bazada saqlanmaydi.")
    print("  Uni hoziroq nusxalab oling.\n")


def cmd_key_add(args) -> None:
    token = generate_token(CLIENT_PREFIX)
    with SessionLocal() as db:
        db.add(
            ApiKey(
                name=args.name,
                key_hash=hash_token(token),
                key_prefix=token[:12],
                rate_limit_per_hour=args.limit,
            )
        )
        db.commit()
    _print_new_token(f"API kalit '{args.name}'", token)


def cmd_device_add(args) -> None:
    token = generate_token(DEVICE_PREFIX)
    with SessionLocal() as db:
        db.add(
            Device(
                name=args.name,
                token_hash=hash_token(token),
                token_prefix=token[:12],
                rate_limit_per_hour=args.limit,
            )
        )
        db.commit()
    _print_new_token(f"Qurilma '{args.name}'", token)
    print("  Bu tokenni Android ilovaning sozlamalar ekraniga kiriting.\n")


def cmd_list(_args) -> None:
    with SessionLocal() as db:
        print("\nAPI KALITLAR")
        print(f"  {'ID':<4} {'NOMI':<24} {'PREFIKS':<14} {'LIMIT/SOAT':<11} FAOL")
        for k in db.scalars(select(ApiKey).order_by(ApiKey.id)):
            print(
                f"  {k.id:<4} {k.name[:23]:<24} {k.key_prefix + '...':<14} "
                f"{k.rate_limit_per_hour:<11} {'ha' if k.is_active else 'yo/q'}"
            )

        print("\nQURILMALAR")
        print(f"  {'ID':<4} {'NOMI':<24} {'PREFIKS':<14} {'OXIRGI KO/RINGAN':<22} FAOL")
        for d in db.scalars(select(Device).order_by(Device.id)):
            seen = d.last_seen_at.strftime("%Y-%m-%d %H:%M:%S") if d.last_seen_at else "-"
            print(
                f"  {d.id:<4} {d.name[:23]:<24} {d.token_prefix + '...':<14} "
                f"{seen:<22} {'ha' if d.is_active else 'yo/q'}"
            )

        total = db.query(Message).count()
        print(f"\nJami xabarlar: {total}\n")


def cmd_disable(args) -> None:
    model = ApiKey if args.kind == "key" else Device
    with SessionLocal() as db:
        obj = db.get(model, args.id)
        if obj is None:
            sys.exit(f"{args.kind} id={args.id} topilmadi")
        obj.is_active = args.enable
        db.commit()
        state = "yoqildi" if args.enable else "o'chirildi"
        print(f"{args.kind} '{obj.name}' {state}")


def main() -> None:
    init_db()

    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("key-add", help="yangi API kalit yaratish")
    p.add_argument("name")
    p.add_argument("--limit", type=int, default=100, help="soatiga xabar limiti")
    p.set_defaults(func=cmd_key_add)

    p = sub.add_parser("device-add", help="yangi qurilma tokeni yaratish")
    p.add_argument("name")
    p.add_argument("--limit", type=int, default=60, help="soatiga SMS limiti")
    p.set_defaults(func=cmd_device_add)

    p = sub.add_parser("list", help="kalit va qurilmalar ro'yxati")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("disable", help="kalit yoki qurilmani o'chirish")
    p.add_argument("kind", choices=["key", "device"])
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_disable, enable=False)

    p = sub.add_parser("enable", help="kalit yoki qurilmani qayta yoqish")
    p.add_argument("kind", choices=["key", "device"])
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_disable, enable=True)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
