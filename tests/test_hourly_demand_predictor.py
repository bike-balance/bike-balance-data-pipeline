from __future__ import annotations

import unittest
from datetime import date, datetime
from decimal import Decimal

from src.predictors.hourly_demand_predictor import (
    FALLBACK_PROFILE,
    FALLBACK_SAME_WEEK,
    PREDICTED_PROFILE,
    UNAVAILABLE_NEW_STATION,
    UNAVAILABLE_SOURCE_DELAY,
    build_hourly_demand_forecast_rows,
    calculate_peak_safe_prediction,
)


PREDICTION_ISSUED_AT = datetime(2026, 8, 10, 9)
FORECAST_AT = datetime(2026, 8, 10, 15)
TRAINING_DATA_END_AT = datetime(2026, 8, 5, 23, 55)


class HourlyDemandPredictorTest(unittest.TestCase):
    def test_calculates_blended_prediction_below_peak_threshold(self) -> None:
        predicted = calculate_peak_safe_prediction(4, 8)

        self.assertEqual(predicted, Decimal("7.00"))

    def test_applies_peak_rule_to_rental_and_blend_to_return(self) -> None:
        source = _source_row(
            same_week_rental_count=5,
            profile_rental_average=20,
            same_week_return_count=4,
            profile_return_average=8,
        )

        forecast = _build_one(source)

        self.assertEqual(forecast["prediction_status"], PREDICTED_PROFILE)
        self.assertEqual(forecast["predicted_rental_count"], Decimal("5.00"))
        self.assertEqual(forecast["predicted_return_count"], Decimal("7.00"))

    def test_applies_peak_rule_to_return_independently(self) -> None:
        source = _source_row(
            same_week_rental_count=2,
            profile_rental_average=6,
            same_week_return_count=7,
            profile_return_average=30,
        )

        forecast = _build_one(source)

        self.assertEqual(forecast["predicted_rental_count"], Decimal("5.00"))
        self.assertEqual(forecast["predicted_return_count"], Decimal("7.00"))

    def test_treats_no_station_activity_on_complete_date_as_zero(self) -> None:
        source = _source_row(
            same_week_date_complete=True,
            same_week_rental_count=0,
            same_week_return_count=0,
            profile_rental_average=4,
            profile_return_average=8,
        )

        forecast = _build_one(source)

        self.assertEqual(forecast["prediction_status"], PREDICTED_PROFILE)
        self.assertEqual(forecast["predicted_rental_count"], Decimal("3.00"))
        self.assertEqual(forecast["predicted_return_count"], Decimal("6.00"))

    def test_uses_profile_fallback_when_same_week_date_is_incomplete(self) -> None:
        source = _source_row(
            same_week_date_complete=False,
            same_week_rental_count=None,
            same_week_return_count=None,
        )

        forecast = _build_one(source)

        self.assertEqual(forecast["prediction_status"], FALLBACK_PROFILE)
        self.assertEqual(forecast["model_name"], "weekday_hour_profile_fallback")
        self.assertEqual(forecast["predicted_rental_count"], Decimal("8.00"))

    def test_marks_incomplete_source_unavailable_without_profile(self) -> None:
        source = _source_row(
            profile_complete_day_count=2,
            same_week_date_complete=False,
            same_week_rental_count=None,
            same_week_return_count=None,
        )

        forecast = _build_one(source)

        self.assertEqual(
            forecast["prediction_status"],
            UNAVAILABLE_SOURCE_DELAY,
        )
        self.assertIsNone(forecast["predicted_rental_count"])
        self.assertIsNone(forecast["predicted_return_count"])

    def test_marks_station_without_demand_history_as_new(self) -> None:
        source = _source_row(
            first_valid_demand_date=None,
            profile_complete_day_count=0,
            profile_rental_average=None,
            profile_return_average=None,
            same_week_date_complete=False,
            same_week_rental_count=None,
            same_week_return_count=None,
        )

        forecast = _build_one(source)

        self.assertEqual(
            forecast["prediction_status"],
            UNAVAILABLE_NEW_STATION,
        )
        self.assertIsNone(forecast["predicted_rental_count"])

    def test_uses_same_week_fallback_for_short_profile_history(self) -> None:
        source = _source_row(
            first_valid_demand_date=date(2026, 7, 20),
            profile_complete_day_count=2,
            profile_rental_average=3,
            profile_return_average=4,
            same_week_rental_count=6,
            same_week_return_count=2,
        )

        forecast = _build_one(source)

        self.assertEqual(forecast["prediction_status"], FALLBACK_SAME_WEEK)
        self.assertEqual(forecast["model_name"], "same_week_demand_fallback")
        self.assertEqual(forecast["predicted_rental_count"], Decimal("6.00"))
        self.assertEqual(forecast["predicted_return_count"], Decimal("2.00"))

    def test_returns_empty_forecast_for_empty_input(self) -> None:
        rows = build_hourly_demand_forecast_rows(
            [],
            PREDICTION_ISSUED_AT,
            FORECAST_AT,
            TRAINING_DATA_END_AT,
        )

        self.assertEqual(rows, [])

    def test_rejects_logical_time_with_microseconds(self) -> None:
        issued_at = datetime(2026, 8, 10, 9, 0, 0, 1)
        forecast_at = datetime(2026, 8, 10, 15, 0, 0, 1)

        with self.assertRaisesRegex(ValueError, "exact hour"):
            build_hourly_demand_forecast_rows(
                [],
                issued_at,
                forecast_at,
                TRAINING_DATA_END_AT,
            )


def _build_one(source: dict[str, object]) -> dict[str, object]:
    return build_hourly_demand_forecast_rows(
        [source],
        PREDICTION_ISSUED_AT,
        FORECAST_AT,
        TRAINING_DATA_END_AT,
    )[0]


def _source_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "station_id": "ST-001",
        "station_name": "테스트 대여소",
        "first_valid_demand_date": date(2026, 1, 1),
        "latest_complete_date": date(2026, 8, 5),
        "profile_complete_day_count": 4,
        "profile_rental_average": Decimal("8"),
        "profile_return_average": Decimal("6"),
        "same_week_date_complete": True,
        "same_week_rental_count": 4,
        "same_week_return_count": 3,
    }
    row.update(overrides)
    return row


if __name__ == "__main__":
    unittest.main()
