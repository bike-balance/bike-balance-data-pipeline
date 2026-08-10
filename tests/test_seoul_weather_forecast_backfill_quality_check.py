from __future__ import annotations

import unittest

from src.quality.seoul_weather_forecast_backfill_quality_check import (
    _failed_checks,
)


class SeoulWeatherForecastBackfillQualityCheckTest(unittest.TestCase):
    def test_fails_when_staging_value_does_not_match_raw(self) -> None:
        metrics = _passing_metrics()
        metrics["staging_raw_value_mismatches"] = 1

        self.assertIn("staging_raw_value_mismatches", _failed_checks(metrics))

    def test_passes_structural_checks_with_source_missing_values(self) -> None:
        metrics = _passing_metrics()
        metrics["invalid_rows"] = 10

        self.assertEqual(_failed_checks(metrics), [])


def _passing_metrics() -> dict[str, object]:
    return {
        "raw_rows": 10,
        "staging_rows": 10,
        "invalid_rows": 0,
        "staging_raw_value_mismatches": 0,
        "mart_rows": 2,
        "duplicate_raw_keys": 0,
        "duplicate_mart_keys": 0,
        "null_issue_times": 0,
        "null_target_times": 0,
        "invalid_time_order": 0,
        "out_of_range_values": 0,
    }


if __name__ == "__main__":
    unittest.main()
