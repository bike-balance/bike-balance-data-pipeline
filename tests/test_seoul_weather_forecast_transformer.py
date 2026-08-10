from __future__ import annotations

import unittest
from datetime import datetime

from src.transforms.seoul_weather_forecast_transformer import (
    build_cleaned_seoul_weather_forecast_row,
    transform_seoul_weather_forecast_row,
)


class SeoulWeatherForecastTransformerTest(unittest.TestCase):
    issued_at = datetime(2026, 8, 3, 8)

    def test_transforms_issue_and_forecast_times(self) -> None:
        cleaned = self._transform_and_clean(_source_item())

        self.assertEqual(cleaned["forecast_issued_at"], self.issued_at)
        self.assertEqual(cleaned["forecast_at"], datetime(2026, 8, 3, 9))
        self.assertEqual(cleaned["grid_x"], 60)
        self.assertEqual(cleaned["grid_y"], 127)
        self.assertTrue(cleaned["is_valid"])

    def test_keeps_explicit_no_precipitation_as_zero(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="PCP", value="강수없음")
        )

        self.assertEqual(cleaned["numeric_value"], 0.0)
        self.assertEqual(cleaned["normalized_value_text"], "강수없음")
        self.assertTrue(cleaned["is_valid"])

    def test_does_not_invent_numeric_value_for_precipitation_range(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="PCP", value="1.0mm 미만")
        )

        self.assertIsNone(cleaned["numeric_value"])
        self.assertEqual(cleaned["normalized_value_text"], "1.0mm 미만")
        self.assertTrue(cleaned["is_valid"])

    def test_keeps_explicit_no_snowfall_as_zero(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="SNO", value="적설없음")
        )

        self.assertEqual(cleaned["numeric_value"], 0.0)
        self.assertTrue(cleaned["is_valid"])

    def test_preserves_missing_precipitation_as_null(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="PCP", value=None)
        )

        self.assertTrue(cleaned["is_valid"])
        self.assertIsNone(cleaned["numeric_value"])
        self.assertIsNone(cleaned["normalized_value_text"])

    def test_accepts_numeric_fileset_precipitation_amount(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="PCP", value="1.500000")
        )

        self.assertEqual(cleaned["numeric_value"], 1.5)
        self.assertTrue(cleaned["is_valid"])

    def test_marks_fileset_missing_value_sentinel_invalid(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="TMP", value="-99.000000")
        )

        self.assertIsNone(cleaned["numeric_value"])
        self.assertFalse(cleaned["is_valid"])
        self.assertIn("missing-value sentinel", cleaned["validation_message"])
        self.assertEqual(cleaned["forecast_value_raw"], "-99.000000")

    def test_recognizes_fileset_float_missing_value_sentinel(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="SNO", value="-999.900024")
        )

        self.assertIsNone(cleaned["numeric_value"])
        self.assertFalse(cleaned["is_valid"])
        self.assertIn("missing-value sentinel", cleaned["validation_message"])

    def test_marks_past_forecast_target_invalid(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(forecast_time="0700")
        )

        self.assertFalse(cleaned["is_valid"])
        self.assertIn(
            "forecast_at must be later than forecast_issued_at",
            cleaned["validation_message"],
        )

    def test_marks_out_of_range_humidity_invalid(self) -> None:
        cleaned = self._transform_and_clean(
            _source_item(category="REH", value="101")
        )

        self.assertFalse(cleaned["is_valid"])
        self.assertIn("outside 0..100", cleaned["validation_message"])

    def test_source_key_keeps_different_issue_snapshots(self) -> None:
        first = transform_seoul_weather_forecast_row(
            _source_item(),
            self.issued_at,
            1,
        )
        second_source = _source_item()
        second_source["baseTime"] = "1100"
        second = transform_seoul_weather_forecast_row(
            second_source,
            datetime(2026, 8, 3, 11),
            1,
        )

        self.assertNotEqual(
            first["source_forecast_key"],
            second["source_forecast_key"],
        )

    def _transform_and_clean(self, source_row):
        raw_row = transform_seoul_weather_forecast_row(
            source_row,
            self.issued_at,
            1,
        )
        return build_cleaned_seoul_weather_forecast_row(raw_row)


def _source_item(
    *,
    category: str = "TMP",
    value: str | None = "28",
    forecast_time: str = "0900",
) -> dict[str, object]:
    return {
        "baseDate": "20260803",
        "baseTime": "0800",
        "fcstDate": "20260803",
        "fcstTime": forecast_time,
        "category": category,
        "fcstValue": value,
        "nx": 60,
        "ny": 127,
    }


if __name__ == "__main__":
    unittest.main()
