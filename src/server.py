#!/usr/bin/env python3
"""Serve TRMNL polling JSON and a local preview of the calendar screen."""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from composio_calendar import ComposioCalendarError, fetch_upcoming  # noqa: E402
from preview import render_preview_html  # noqa: E402
from transform import shape_payload  # noqa: E402

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8787"))
POLL_TOKEN = os.environ.get("TRMNL_POLL_TOKEN", "").strip()


def current_payload() -> dict:
    snapshot = os.environ.get("CALENDAR_SNAPSHOT", "").strip()
    if snapshot:
        raw = json.loads(Path(snapshot).read_text(encoding="utf-8"))
        return shape_payload(
            raw.get("events") or raw.get("items") or [],
            holidays=raw.get("holidays") or [],
            timezone_name=raw.get("timezone") or "Europe/Brussels",
        )
    fetched = fetch_upcoming()
    return shape_payload(
        fetched["events"],
        holidays=fetched["holidays"],
        timezone_name=fetched["timezone"],
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A003
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))

    def _unauthorized(self) -> bool:
        if not POLL_TOKEN:
            return False
        header = self.headers.get("Authorization", "")
        query_token = ""
        if "?" in self.path:
            from urllib.parse import parse_qs

            query_token = (parse_qs(urlparse(self.path).query).get("token") or [""])[0]
        return header != f"Bearer {POLL_TOKEN}" and query_token != POLL_TOKEN

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in {"/calendar.json", "/"}:
            if path == "/calendar.json" and self._unauthorized():
                self._send(401, b'{"error":"unauthorized"}', "application/json")
                return
            try:
                payload = current_payload()
            except ComposioCalendarError as exc:
                self._send(503, json.dumps({"error": str(exc)}).encode("utf-8"), "application/json")
                return
            if path == "/":
                html = render_preview_html(payload)
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
                return
            self._send(200, json.dumps(payload).encode("utf-8"), "application/json")
            return
        if path == "/health":
            self._send(200, b'{"ok":true}', "application/json")
            return
        self._send(404, b'{"error":"not found"}', "application/json")


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Serving preview on http://{HOST}:{PORT}/ and JSON on /calendar.json", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
