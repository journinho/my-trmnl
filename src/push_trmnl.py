#!/usr/bin/env python3
"""Fetch the week from Composio and push it to a TRMNL webhook plugin."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from composio_calendar import fetch_upcoming  # noqa: E402
from transform import shape_payload  # noqa: E402


def main() -> None:
    webhook = os.environ.get("TRMNL_WEBHOOK_URL", "").strip()
    if not webhook:
        raise SystemExit("TRMNL_WEBHOOK_URL is not set")
    fetched = fetch_upcoming()
    payload = shape_payload(
        fetched["events"],
        holidays=fetched["holidays"],
        timezone_name=fetched["timezone"],
        now=datetime.fromisoformat(fetched["fetched_at"]),
    )
    body = json.dumps({"merge_variables": payload}, separators=(",", ":")).encode("utf-8")
    if len(body) > 5000:
        raise SystemExit(f"Payload is {len(body)} bytes; TRMNL webhook limit is 5 KB")
    request = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            print(response.status, response.read().decode("utf-8", errors="replace")[:300])
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"TRMNL webhook failed ({exc.code}): {exc.read().decode('utf-8', errors='replace')}") from exc


if __name__ == "__main__":
    main()
