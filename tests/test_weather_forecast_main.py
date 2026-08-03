from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from src.weather_forecast_main import latest_available_forecast_issue_at


SEOUL_TIMEZONE = ZoneInfo("Asia/Seoul")


class WeatherForecastMainTest(unittest.TestCase):
    def test_uses_latest_released_issue(self) -> None:
        issue_at = latest_available_forecast_issue_at(
            release_delay_minutes=15,
            now=datetime(2026, 8, 3, 8, 20, tzinfo=SEOUL_TIMEZONE),
        )

        self.assertEqual(issue_at, datetime(2026, 8, 3, 8))

    def test_uses_previous_day_before_first_issue_release(self) -> None:
        issue_at = latest_available_forecast_issue_at(
            release_delay_minutes=15,
            now=datetime(2026, 8, 3, 2, 10, tzinfo=SEOUL_TIMEZONE),
        )

        self.assertEqual(issue_at, datetime(2026, 8, 2, 23))


if __name__ == "__main__":
    unittest.main()
