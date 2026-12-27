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
    def test_builds_a_seven_day_week(self) -> None:
        fixture = json.loads((ROOT / "fixtures" / "sample_events.json").read_text())
        now = datetime(2026, 12, 28, 8, 0, tzinfo=ZoneInfo("Europe/Brussels"))
        payload = shape_payload(
            fixture["events"],
            holidays=fixture["holidays"],
            timezone_name="Europe/Brussels",
            now=now,
        )
        self.assertEqual(len(payload["days"]), 7)
        self.assertEqual(payload["days"][0]["label"], "Today")
        self.assertTrue(payload["days"][0]["is_today"])
        titles = [event["title"] for event in payload["today"]["events"]]
        self.assertEqual(titles, ["Team standup", "Design review"])
        self.assertEqual(payload["today"]["events"][0]["time"], "09:30")
        tomorrow_titles = [event["title"] for event in payload["days"][1]["events"]]
        self.assertIn("All-day offsite", tomorrow_titles)
        holiday_titles = [event["title"] for event in payload["days"][4]["events"]]
        self.assertIn("Public holiday", holiday_titles)
        self.assertEqual(payload["heading"], "28 Dec – 3 Jan")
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
        self.assertTrue(payload["today"]["empty"])
        self.assertEqual(len(payload["days"]), 7)


if __name__ == "__main__":
    unittest.main()
