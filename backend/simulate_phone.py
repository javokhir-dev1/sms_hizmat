#!/usr/bin/env python3
"""Telefonni taqlid qiladi -- Android ilovasi bilan bir xil protokol.

Haqiqiy telefonsiz butun oqimni sinash uchun. SMS aslida yuborilmaydi,
faqat ekranga chiqariladi.

    python simulate_phone.py --url http://127.0.0.1:8000 --token dv_...
    python simulate_phone.py ... --fail-rate 0.3   # xatolarni sinash
"""

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request

VERSION = "sim-1.0.0"


class Phone:
    def __init__(self, base_url: str, token: str, fail_rate: float):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.fail_rate = fail_rate
        self.sent = 0

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "X-Device-Token": self.token,
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or "{}")

    def run(self) -> None:
        info = self._request("POST", "/api/v1/device/heartbeat",
                             {"battery_level": 85, "app_version": VERSION})
        print(f"Ulandi: {info['name']} | limit {info['rate_limit_per_hour']}/soat "
              f"| interval {info['poll_interval_seconds']}s")
        print("To'xtatish uchun Ctrl+C\n")

        interval = info["poll_interval_seconds"]
        cycle = 0

        while True:
            try:
                result = self._request("GET", "/api/v1/device/poll?max=5")
                interval = result["poll_interval_seconds"]

                reports = [self._deliver(m) for m in result["messages"]]
                if reports:
                    ack = self._request("POST", "/api/v1/device/report",
                                        {"reports": reports})
                    print(f"  hisobot yuborildi: {ack['accepted']} ta\n")

                cycle += 1
                if cycle % 6 == 0:
                    self._request("POST", "/api/v1/device/heartbeat",
                                  {"battery_level": 85, "app_version": VERSION})

            except urllib.error.HTTPError as e:
                print(f"  HTTP {e.code}: {e.read().decode()[:200]}", file=sys.stderr)
            except Exception as e:
                print(f"  ulanish xatosi: {e}", file=sys.stderr)

            time.sleep(interval)

    def _deliver(self, msg: dict) -> dict:
        """SMS yuborishni taqlid qiladi."""
        time.sleep(1)  # operator javobini kutish

        if random.random() < self.fail_rate:
            reason = random.choice(["tarmoq yo'q", "radio o'chiq", "umumiy xato"])
            print(f"  XATO  {msg['phone']}: {reason}")
            return {"uid": msg["uid"], "status": "failed", "error": reason}

        self.sent += 1
        print(f"  SMS   {msg['phone']}: {msg['text'][:60]}")
        return {"uid": msg["uid"], "status": "delivered"}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--token", required=True, help="dv_ bilan boshlanadigan token")
    p.add_argument("--fail-rate", type=float, default=0.0,
                   help="0.0-1.0 -- sun'iy xato ulushi")
    args = p.parse_args()

    try:
        Phone(args.url, args.token, args.fail_rate).run()
    except KeyboardInterrupt:
        print("\nto'xtatildi")


if __name__ == "__main__":
    main()
