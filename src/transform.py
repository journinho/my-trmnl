"""Shape Google Calendar events into the JSON a TRMNL private plugin polls."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Europe/Brussels"
WEEK_DAYS = 7
MAX_ALL_DAY_PER_DAY = 2
MAX_TIMED_PER_DAY = 4


def _parse_day(value: str) -> date:
    return date.fromisoformat(value[:10])


def _event_bounds(event: dict[str, Any], tz: ZoneInfo) -> tuple[datetime, datetime, bool]:
    start = event.get("start") or {}
    end = event.get("end") or {}
    if start.get("date"):
        start_day = _parse_day(start["date"])
        end_day = _parse_day(end.get("date") or start["date"])
        start_dt = datetime(start_day.year, start_day.month, start_day.day, tzinfo=tz)
        end_dt = datetime(end_day.year, end_day.month, end_day.day, tzinfo=tz)
        return start_dt, end_dt, True
    start_dt = datetime.fromisoformat(start["dateTime"]).astimezone(tz)
    end_raw = end.get("dateTime") or start["dateTime"]
    end_dt = datetime.fromisoformat(end_raw).astimezone(tz)
    return start_dt, end_dt, False


def _self_declined(event: dict[str, Any]) -> bool:
    for attendee in event.get("attendees") or []:
        if attendee.get("self") and attendee.get("responseStatus") == "declined":
            return True
    return False


def _skip(event: dict[str, Any]) -> bool:
    if event.get("status") == "cancelled":
        return True
    if event.get("eventType") == "workingLocation":
        return True
    if _self_declined(event):
        return True
    return False


def _overlaps_day(start: datetime, end: datetime, day: date) -> bool:
    day_start = datetime(day.year, day.month, day.day, tzinfo=start.tzinfo)
    day_end = day_start + timedelta(days=1)
    return start < day_end and end > day_start


def _format_time(start: datetime, end: datetime, all_day: bool) -> str:
    if all_day:
        return "All day"
    if start.date() == end.date():
        return f"{start:%H:%M}"
    return f"{start:%H:%M}"


def _clean_title(event: dict[str, Any]) -> str:
    title = (event.get("summary") or "Busy").strip()
    return title or "Busy"


def shape_payload(
    events: list[dict[str, Any]],
    *,
    holidays: list[dict[str, Any]] | None = None,
    timezone_name: str = DEFAULT_TIMEZONE,
    now: datetime | None = None,
    days: int = WEEK_DAYS,
) -> dict[str, Any]:
    tz = ZoneInfo(timezone_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    today = now.date()
    holiday_events = holidays or []
    week_end = today + timedelta(days=days - 1)

    day_buckets: list[dict[str, Any]] = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        day_buckets.append(
            {
                "date": day.isoformat(),
                "label": "Today" if day == today else day.strftime("%a"),
                "weekday": day.strftime("%a"),
                "day_number": str(day.day),
                "month": day.strftime("%b"),
                "is_today": day == today,
                "events": [],
            }
        )

    combined = [("holiday", item) for item in holiday_events] + [("event", item) for item in events]
    prepared: list[tuple[int, datetime, dict[str, Any], datetime, datetime, bool]] = []
    for kind, event in combined:
        if kind == "event" and _skip(event):
            continue
        if not (event.get("start") or {}).get("date") and not (event.get("start") or {}).get("dateTime"):
            continue
        start, end, all_day = _event_bounds(event, tz)
        holiday_rank = 0 if kind == "holiday" else 1
        prepared.append((holiday_rank, start, event, start, end, all_day))
    prepared.sort(key=lambda row: (row[0], not row[5], row[1], _clean_title(row[2])))

    for bucket in day_buckets:
        day = date.fromisoformat(bucket["date"])
        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for _, _, event, start, end, all_day in prepared:
            if not _overlaps_day(start, end, day):
                continue
            title = _clean_title(event)
            time_label = _format_time(start, end, all_day)
            key = (time_label, title)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "title": title,
                    "time": time_label,
                    "all_day": all_day,
                    "location": (event.get("location") or "").strip(),
                }
            )
        all_day_rows = [row for row in rows if row["all_day"]]
        timed_rows = [row for row in rows if not row["all_day"]]
        visible = all_day_rows[:MAX_ALL_DAY_PER_DAY] + timed_rows[:MAX_TIMED_PER_DAY]
        extra = (len(all_day_rows) - min(len(all_day_rows), MAX_ALL_DAY_PER_DAY)) + (
            len(timed_rows) - min(len(timed_rows), MAX_TIMED_PER_DAY)
        )
        bucket["events"] = visible
        bucket["more_count"] = extra
        bucket["empty"] = len(bucket["events"]) == 0

    today_bucket = day_buckets[0]
    return {
        "timezone": timezone_name,
        "updated_at": now.strftime("%a %-d %b, %H:%M"),
        "heading": f"{today:%-d %b} – {week_end:%-d %b}",
        "week_label": "This week",
        "today": today_bucket,
        "days": day_buckets,
        "has_events": any(not bucket["empty"] for bucket in day_buckets),
    }
