#!/usr/bin/env python3
"""Build a local HTML preview from a snapshot or from Composio."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from composio_calendar import fetch_upcoming  # noqa: E402
from preview import render_preview_html  # noqa: E402
from transform import shape_payload  # noqa: E402


def load_snapshot(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    now = None
    if raw.get("now"):
        now = datetime.fromisoformat(raw["now"])
    payload = shape_payload(
        raw.get("events") or raw.get("items") or [],
        holidays=raw.get("holidays") or [],
        timezone_name=raw.get("timezone") or "Europe/Brussels",
        now=now,
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, help="Local JSON snapshot of events")
    parser.add_argument("--from-composio", action="store_true")
    parser.add_argument("--device", choices=("x", "og"), default="x")
    parser.add_argument("--out", type=Path, default=ROOT / "preview" / "out" / "index.html")
    args = parser.parse_args()

    if args.from_composio:
        fetched = fetch_upcoming()
        payload = shape_payload(
            fetched["events"],
            holidays=fetched["holidays"],
            timezone_name=fetched["timezone"],
            now=datetime.fromisoformat(fetched["fetched_at"]),
        )
    elif args.snapshot:
        payload = load_snapshot(args.snapshot)
    else:
        payload = load_snapshot(ROOT / "fixtures" / "sample_events.json")
        # Sample fixture is dated; pin preview clock so the sample still lands on Today.
        raw = json.loads((ROOT / "fixtures" / "sample_events.json").read_text())
        payload = shape_payload(
            raw["events"],
            holidays=raw["holidays"],
            timezone_name=raw["timezone"],
            now=datetime(2026, 12, 28, 8, 0, tzinfo=ZoneInfo("Europe/Brussels")),
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_preview_html(payload, device=args.device), encoding="utf-8")
    payload_path = args.out.with_name("payload.json")
    payload_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
