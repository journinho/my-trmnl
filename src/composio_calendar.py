"""Fetch Google Calendar events through Composio. No Google tokens live here."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

COMPOSIO_EXECUTE_URL = "https://backend.composio.dev/api/v3/tools/execute/{tool_slug}"
DEFAULT_TIMEZONE = "Europe/Brussels"
DEFAULT_DAYS = 7
PRIMARY_CALENDAR = "primary"
HOLIDAY_CALENDAR = "en.be#holiday@group.v.calendar.google.com"


class ComposioCalendarError(RuntimeError):
    pass


def _require_api_key() -> str:
    key = os.environ.get("COMPOSIO_API_KEY", "").strip()
    if not key:
        raise ComposioCalendarError(
            "COMPOSIO_API_KEY is not set. Create a Composio project API key and "
            "export it on the host that serves the polling URL. Do not paste it into chat."
        )
    return key


def execute_tool(tool_slug: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Call a Composio tool with the already-connected Google Calendar account."""
    body: dict[str, Any] = {"arguments": arguments}
    user_id = os.environ.get("COMPOSIO_USER_ID", "").strip()
    connected_account_id = os.environ.get("COMPOSIO_CONNECTED_ACCOUNT_ID", "").strip()
    if connected_account_id:
        body["connected_account_id"] = connected_account_id
    if user_id:
        body["user_id"] = user_id

    request = urllib.request.Request(
        COMPOSIO_EXECUTE_URL.format(tool_slug=tool_slug),
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": _require_api_key(),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ComposioCalendarError(f"Composio {tool_slug} failed ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise ComposioCalendarError(f"Composio {tool_slug} request failed: {exc}") from exc

    if not payload.get("successful", True) and payload.get("error"):
        raise ComposioCalendarError(f"Composio {tool_slug} error: {payload['error']}")
    data = payload.get("data", payload)
    if isinstance(data, dict) and "data" in data and isinstance(data["data"], dict):
        data = data["data"]
    if not isinstance(data, dict):
        raise ComposioCalendarError(f"Composio {tool_slug} returned an unexpected payload")
    return data


def _window(now: datetime, days: int, timezone_name: str) -> tuple[str, str]:
    tz = ZoneInfo(timezone_name)
    local_now = now.astimezone(tz)
    today = local_now.date()
    sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    start = datetime(sunday.year, sunday.month, sunday.day, tzinfo=tz)
    end = start + timedelta(days=days)
    return start.isoformat(), end.isoformat()


def list_events(
    calendar_id: str,
    time_min: str,
    time_max: str,
    timezone_name: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page_token = None
    while True:
        arguments: dict[str, Any] = {
            "calendarId": calendar_id,
            "timeMin": time_min,
            "timeMax": time_max,
            "timeZone": timezone_name,
            "singleEvents": True,
            "orderBy": "startTime",
            "maxResults": 250,
            "fields": "items(id,status,summary,start,end,location,transparency,eventType,attendees),nextPageToken,timeZone,summary",
        }
        if page_token:
            arguments["pageToken"] = page_token
        data = execute_tool("GOOGLECALENDAR_EVENTS_LIST", arguments)
        items.extend(data.get("items") or [])
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return items


def fetch_upcoming(
    *,
    now: datetime | None = None,
    timezone_name: str | None = None,
    days: int = DEFAULT_DAYS,
    include_holidays: bool = True,
) -> dict[str, Any]:
    timezone_name = timezone_name or os.environ.get("CALENDAR_TIMEZONE", DEFAULT_TIMEZONE)
    now = now or datetime.now(ZoneInfo(timezone_name))
    time_min, time_max = _window(now, days, timezone_name)
    calendar_id = os.environ.get("GOOGLE_CALENDAR_ID", PRIMARY_CALENDAR)
    events = list_events(calendar_id, time_min, time_max, timezone_name)
    holidays: list[dict[str, Any]] = []
    if include_holidays:
        holiday_id = os.environ.get("HOLIDAY_CALENDAR_ID", HOLIDAY_CALENDAR)
        if holiday_id:
            try:
                holidays = list_events(holiday_id, time_min, time_max, timezone_name)
            except ComposioCalendarError:
                holidays = []
    return {
        "timezone": timezone_name,
        "time_min": time_min,
        "time_max": time_max,
        "events": events,
        "holidays": holidays,
        "fetched_at": now.isoformat(),
    }
