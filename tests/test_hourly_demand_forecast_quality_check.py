from __future__ import annotations

import unittest

from src.quality.hourly_demand_forecast_quality_check import (
    find_failed_quality_checks,
)


class HourlyDemandForecastQualityCheckTest(unittest.TestCase):
    def test_passes_complete_serving_batch(self) -> None:
        self.assertEqual(find_failed_quality_checks(_passing_metrics()), [])

    def test_fails_station_coverage_and_value_checks(self) -> None:
        metrics = _passing_metrics()
        metrics["forecast_rows"] = 9
        metrics["missing_station_rows"] = 1
        metrics["invalid_available_values"] = 1

        failures = find_failed_quality_checks(metrics)

        self.assertIn("station_coverage", failures)
        self.assertIn("missing_station_rows", failures)
        self.assertIn("invalid_available_values", failures)


def _passing_metrics() -> dict[str, object]:
    return {
        "valid_station_rows": 10,
        "forecast_rows": 10,
        "duplicate_keys": 0,
        "invalid_available_values": 0,
        "invalid_unavailable_values": 0,
        "net_calculation_mismatches": 0,
        "horizon_mismatches": 0,
        "missing_station_rows": 0,
        "unexpected_station_rows": 0,
        "v1_contract_mismatches": 0,
        "min_training_data_end_at": "2026-08-05 23:55:00",
        "max_training_data_end_at": "2026-08-05 23:55:00",
    }


if __name__ == "__main__":
    unittest.main()
