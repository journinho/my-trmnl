"""Shape Google Calendar events into a Sunday-start week grid for TRMNL."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Europe/Brussels"
WEEK_DAYS = 7
GRID_START_HOUR = 8
GRID_END_HOUR = 20
MAX_ALL_DAY_LANES = 3


def week_start_sunday(day: date) -> date:
    return day - timedelta(days=(day.weekday() + 1) % 7)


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


def _clean_title(event: dict[str, Any]) -> str:
    title = (event.get("summary") or "Busy").strip()
    return title or "Busy"


def _minutes(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def _clamp_pct(value: float) -> str:
    return f"{max(0.0, min(100.0, value)):.2f}"


def _pack_overlaps(events: list[dict[str, Any]]) -> None:
    ordered = sorted(events, key=lambda item: (item["start_min"], item["end_min"], item["title"]))
    active: list[dict[str, Any]] = []
    cluster: list[dict[str, Any]] = []

    def flush() -> None:
        if not cluster:
            return
        width = max(item["col"] for item in cluster) + 1
        for item in cluster:
            item["cols"] = width
            item["left"] = _clamp_pct(item["col"] * 100 / width)
            item["width"] = _clamp_pct(100 / width - 1.5)
        cluster.clear()

    for event in ordered:
        active = [item for item in active if item["end_min"] > event["start_min"]]
        if not active:
            flush()
        used = {item["col"] for item in active}
        col = 0
        while col in used:
            col += 1
        event["col"] = col
        active.append(event)
        cluster.append(event)
    flush()


def _place_all_day(
    bars: list[dict[str, Any]],
    week_start: date,
) -> list[dict[str, Any]]:
    lanes: list[list[tuple[int, int]]] = [[] for _ in range(MAX_ALL_DAY_LANES)]
    placed: list[dict[str, Any]] = []
    week_end = week_start + timedelta(days=WEEK_DAYS)
    for bar in sorted(bars, key=lambda item: (item["start_col"], -item["span"], item["title"])):
        start_col = bar["start_col"]
        end_col = start_col + bar["span"]
        lane_index = None
        for index, lane in enumerate(lanes):
            if all(end_col <= occupied_start or start_col >= occupied_end for occupied_start, occupied_end in lane):
                lane_index = index
                break
        if lane_index is None:
            continue
        lanes[lane_index].append((start_col, end_col))
        placed.append(
            {
                "title": bar["title"],
                "start_col": start_col + 1,
                "span": bar["span"],
                "lane": lane_index + 1,
                "holiday": bar["holiday"],
            }
        )
    return placed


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
    start = week_start_sunday(today)
    week_end = start + timedelta(days=days - 1)
    holiday_events = holidays or []
    grid_start = GRID_START_HOUR * 60
    grid_end = GRID_END_HOUR * 60
    grid_span = grid_end - grid_start

    day_buckets: list[dict[str, Any]] = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        day_buckets.append(
            {
                "date": day.isoformat(),
                "weekday": day.strftime("%a").upper(),
                "day_number": str(day.day),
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
        event_start, event_end, all_day = _event_bounds(event, tz)
        holiday_rank = 0 if kind == "holiday" else 1
        prepared.append((holiday_rank, event_start, event, event_start, event_end, all_day))
    prepared.sort(key=lambda row: (row[0], row[1], _clean_title(row[2])))

    all_day_source: list[dict[str, Any]] = []
    seen_all_day: set[str] = set()
    for holiday_rank, _, event, event_start, event_end, all_day in prepared:
        if not all_day:
            continue
        title = _clean_title(event)
        if title in seen_all_day:
            continue
        start_day = max(event_start.date(), start)
        end_day = min(event_end.date(), start + timedelta(days=days))
        if start_day >= end_day:
            continue
        seen_all_day.add(title)
        all_day_source.append(
            {
                "title": title,
                "start_col": (start_day - start).days,
                "span": (end_day - start_day).days,
                "holiday": holiday_rank == 0,
            }
        )

    for bucket in day_buckets:
        day = date.fromisoformat(bucket["date"])
        day_start = datetime(day.year, day.month, day.day, tzinfo=tz)
        day_end = day_start + timedelta(days=1)
        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, int]] = set()
        for _, _, event, event_start, event_end, all_day in prepared:
            if all_day or not (event_start < day_end and event_end > day_start):
                continue
            clipped_start = max(event_start, day_start)
            clipped_end = min(event_end, day_end)
            start_min = _minutes(clipped_start)
            end_min = _minutes(clipped_end) if clipped_end.date() == day else 24 * 60
            if end_min <= grid_start or start_min >= grid_end:
                continue
            visible_start = max(start_min, grid_start)
            visible_end = min(max(end_min, visible_start + 20), grid_end)
            title = _clean_title(event)
            key = (title, start_min)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "title": title,
                    "time": f"{event_start:%H:%M}",
                    "start_min": start_min,
                    "end_min": end_min,
                    "top": _clamp_pct((visible_start - grid_start) * 100 / grid_span),
                    "height": _clamp_pct((visible_end - visible_start) * 100 / grid_span),
                    "left": "0",
                    "width": "98.5",
                    "col": 0,
                    "cols": 1,
                }
            )
        _pack_overlaps(rows)
        bucket["events"] = [
            {
                "title": row["title"],
                "time": row["time"],
                "top": row["top"],
                "height": row["height"],
                "left": row["left"],
                "width": row["width"],
            }
            for row in rows
        ]
        bucket["empty"] = len(bucket["events"]) == 0

    hours = [{"label": f"{hour:02d}:00", "top": _clamp_pct((hour - GRID_START_HOUR) * 100 / (GRID_END_HOUR - GRID_START_HOUR))} for hour in range(GRID_START_HOUR, GRID_END_HOUR)]
    now_top = None
    if start <= today <= week_end and grid_start <= _minutes(now) <= grid_end:
        now_top = _clamp_pct((_minutes(now) - grid_start) * 100 / grid_span)

    return {
        "timezone": timezone_name,
        "updated_at": now.strftime("%a %-d %b, %H:%M"),
        "heading": f"{start:%-d %b} – {week_end:%-d %b}",
        "week_label": f"{start:%B %Y}" if start.month == week_end.month else f"{start:%b}–{week_end:%b %Y}",
        "days": day_buckets,
        "all_day": _place_all_day(all_day_source, start),
        "all_day_lanes": max((bar["lane"] for bar in _place_all_day(all_day_source, start)), default=1),
        "hours": hours,
        "now_top": now_top,
        "today_index": (today - start).days + 1,
        "has_events": bool(all_day_source) or any(not bucket["empty"] for bucket in day_buckets),
    }
