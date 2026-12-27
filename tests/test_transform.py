import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from transform import shape_payload  # noqa: E402


class TransformTests(unittest.TestCase):
    def test_builds_a_sunday_week_grid(self) -> None:
        fixture = json.loads((ROOT / "fixtures" / "sample_events.json").read_text())
        now = datetime(2026, 12, 28, 8, 0, tzinfo=ZoneInfo("Europe/Brussels"))
        payload = shape_payload(
            fixture["events"],
            holidays=fixture["holidays"],
            timezone_name="Europe/Brussels",
            now=now,
        )
        self.assertEqual(len(payload["days"]), 7)
        self.assertEqual(payload["days"][0]["weekday"], "SUN")
        self.assertEqual(payload["days"][1]["day_number"], "28")
        self.assertTrue(payload["days"][1]["is_today"])
        monday_titles = [event["title"] for event in payload["days"][1]["events"]]
        self.assertEqual(monday_titles, ["Team standup", "Design review"])
        self.assertEqual(payload["days"][1]["events"][0]["time"], "09:30")
        self.assertTrue(any(bar["title"] == "All-day offsite" for bar in payload["all_day"]))
        self.assertTrue(any(bar["title"] == "Public holiday" and bar["holiday"] for bar in payload["all_day"]))
        self.assertEqual(payload["heading"], "27 Dec – 2 Jan")
        self.assertTrue(payload["has_events"])

    def test_skips_declined_events(self) -> None:
        now = datetime(2026, 12, 28, 8, 0, tzinfo=ZoneInfo("Europe/Brussels"))
        payload = shape_payload(
            [
                {
                    "status": "confirmed",
                    "summary": "Skip me",
                    "start": {"dateTime": "2026-12-28T10:00:00+01:00"},
                    "end": {"dateTime": "2026-12-28T11:00:00+01:00"},
                    "attendees": [{"self": True, "responseStatus": "declined"}],
                }
            ],
            now=now,
        )
        self.assertTrue(payload["days"][1]["empty"])
        self.assertEqual(len(payload["days"]), 7)

    def test_places_overlapping_events_side_by_side(self) -> None:
        now = datetime(2026, 12, 28, 8, 0, tzinfo=ZoneInfo("Europe/Brussels"))
        payload = shape_payload(
            [
                {
                    "status": "confirmed",
                    "summary": "Standup",
                    "start": {"dateTime": "2026-12-28T11:15:00+01:00"},
                    "end": {"dateTime": "2026-12-28T11:30:00+01:00"},
                },
                {
                    "status": "confirmed",
                    "summary": "Kickoff",
                    "start": {"dateTime": "2026-12-28T11:00:00+01:00"},
                    "end": {"dateTime": "2026-12-28T11:50:00+01:00"},
                },
            ],
            now=now,
        )
        events = payload["days"][1]["events"]
        self.assertEqual(len(events), 2)
        self.assertEqual({event["width"] for event in events}, {"48.50"})


if __name__ == "__main__":
    unittest.main()
