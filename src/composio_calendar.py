"""Fetch Google Calendar events through Composio. No Google tokens live here."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

COMPOSIO_MCP_URL = "https://connect.composio.dev/mcp"
DEFAULT_TIMEZONE = "Europe/Brussels"
DEFAULT_DAYS = 7
PRIMARY_CALENDAR = "primary"
HOLIDAY_CALENDAR = "en.be#holiday@group.v.calendar.google.com"


class ComposioCalendarError(RuntimeError):
    pass


def _require_api_key() -> str:
    key = os.environ.get("COMPOSIO_CONSUMER_KEY", "").strip() or os.environ.get("COMPOSIO_API_KEY", "").strip()
    if not key:
        raise ComposioCalendarError(
            "COMPOSIO_CONSUMER_KEY is not set. Use the Composio For You consumer key. "
            "Do not paste it into chat."
        )
    return key


def _parse_mcp_body(raw: str, content_type: str) -> dict[str, Any] | None:
    text = raw.strip()
    if not text:
        return None
    if "text/event-stream" in content_type or text.startswith("event:") or text.startswith("data:"):
        last = None
        for block in text.split("\n\n"):
            data = "".join(line[5:].strip() for line in block.splitlines() if line.startswith("data:"))
            if data:
                try:
                    last = json.loads(data)
                except json.JSONDecodeError as exc:
                    raise ComposioCalendarError("Composio MCP returned an unreadable response") from exc
        return last
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ComposioCalendarError("Composio MCP returned an unreadable response") from exc
    return parsed if isinstance(parsed, dict) else None


def _mcp_post(consumer_key: str, payload: dict[str, Any], session_id: str | None) -> tuple[dict[str, Any] | None, str | None]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "x-consumer-api-key": consumer_key,
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    request = urllib.request.Request(
        COMPOSIO_MCP_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8")
            content_type = response.headers.get("Content-Type", "")
            next_session = response.headers.get("Mcp-Session-Id") or session_id
    except urllib.error.HTTPError as exc:
        raise ComposioCalendarError(f"Composio MCP HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise ComposioCalendarError("Composio MCP request failed") from exc
    return _parse_mcp_body(raw, content_type), next_session


def execute_tool(tool_slug: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """List calendar events through Composio Connect MCP."""
    if tool_slug != "GOOGLECALENDAR_EVENTS_LIST":
        raise ComposioCalendarError("Only Google Calendar event listings are requested")
    consumer_key = _require_api_key()
    init, session_id = _mcp_post(
        consumer_key,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "trmnl-calendar", "version": "1.0.0"},
            },
        },
        None,
    )
    if not init or init.get("error"):
        raise ComposioCalendarError("Composio MCP initialize failed")
    _mcp_post(consumer_key, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session_id)
    message, _ = _mcp_post(
        consumer_key,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "COMPOSIO_MULTI_EXECUTE_TOOL",
                "arguments": {
                    "tools": [{"tool_slug": tool_slug, "arguments": arguments}],
                    "sync_response_to_workbench": False,
                    "thought": "List Google Calendar events.",
                    "current_step": "FETCHING_EVENTS",
                },
            },
        },
        session_id,
    )
    if not message or message.get("error"):
        raise ComposioCalendarError("Composio MCP tool call failed")
    result = message.get("result") or {}
    if result.get("isError"):
        raise ComposioCalendarError("Composio MCP tool returned an error")
    payload: Any = result.get("structuredContent")
    if payload is None:
        texts = [part.get("text", "") for part in result.get("content") or [] if part.get("type") == "text"]
        try:
            payload = json.loads("".join(texts) or "{}")
        except json.JSONDecodeError as exc:
            raise ComposioCalendarError("Composio MCP tool returned non-JSON content") from exc
    data = payload.get("data", payload) if isinstance(payload, dict) else {}
    results = data.get("results") if isinstance(data, dict) else None
    first = results[0] if results else data
    response = first.get("response", first) if isinstance(first, dict) else {}
    inner = response.get("data", response) if isinstance(response, dict) else {}
    if not isinstance(inner, dict):
        raise ComposioCalendarError("Composio MCP returned an unexpected payload")
    return inner


def _window(now: datetime, days: int, timezone_name: str) -> tuple[str, str]:
    tz = ZoneInfo(timezone_name)
    local_now = now.astimezone(tz)
    today = local_now.date()
    monday = today - timedelta(days=today.weekday())
    start = datetime(monday.year, monday.month, monday.day, tzinfo=tz)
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
