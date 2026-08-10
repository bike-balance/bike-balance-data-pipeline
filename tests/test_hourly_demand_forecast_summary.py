from __future__ import annotations

import unittest
from datetime import datetime

from src.monitoring.hourly_demand_forecast_summary import (
    build_hourly_demand_forecast_summary,
)
from src.notifications.slack_notifier import (
    build_hourly_demand_forecast_success_message,
)


class HourlyDemandForecastSummaryTest(unittest.TestCase):
    def test_builds_status_counts_and_slack_message(self) -> None:
        summary = build_hourly_demand_forecast_summary(
            prediction_issued_at=datetime(2026, 8, 10, 9),
            forecast_at=datetime(2026, 8, 10, 15),
            forecast_rows=[
                {"prediction_status": "PREDICTED_PROFILE"},
                {"prediction_status": "FALLBACK_PROFILE"},
            ],
            upserted_rows=2,
        )

        message = build_hourly_demand_forecast_success_message(summary)

        self.assertEqual(summary["status_counts"]["PREDICTED_PROFILE"], 1)
        self.assertIn("prediction.station_demand_hourly_forecast", message)
        self.assertIn("prediction_issued_at: 2026-08-10 09:00:00", message)
        self.assertIn("FALLBACK_PROFILE: 1", message)


if __name__ == "__main__":
    unittest.main()
