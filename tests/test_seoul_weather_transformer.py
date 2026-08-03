from __future__ import annotations

import unittest
from datetime import date, datetime

from src.transforms.seoul_weather_transformer import (
    build_cleaned_seoul_weather_row,
    transform_seoul_weather_row,
)


class SeoulWeatherTransformerTest(unittest.TestCase):
    source_date = date(2026, 8, 1)

    def test_preserves_missing_precipitation_as_null(self) -> None:
        raw_row = transform_seoul_weather_row(
            _source_row(rn="", hr3Fhsc=""),
            self.source_date,
            1,
        )

        cleaned_row = build_cleaned_seoul_weather_row(raw_row)

        self.assertIsNone(cleaned_row["precipitation_mm"])
        self.assertIsNone(cleaned_row["snowfall_cm"])
        self.assertTrue(cleaned_row["is_valid"])
        self.assertEqual(cleaned_row["weather_at"], datetime(2026, 8, 1, 0, 0))

    def test_keeps_explicit_zero_precipitation(self) -> None:
        raw_row = transform_seoul_weather_row(
            _source_row(rn="0", hr3Fhsc="0"),
            self.source_date,
            1,
        )

        cleaned_row = build_cleaned_seoul_weather_row(raw_row)

        self.assertEqual(cleaned_row["precipitation_mm"], 0.0)
        self.assertEqual(cleaned_row["snowfall_cm"], 0.0)
        self.assertTrue(cleaned_row["is_valid"])

    def test_marks_out_of_range_values_invalid(self) -> None:
        raw_row = transform_seoul_weather_row(
            _source_row(rn="-1", hm="101", ws="-0.1", hr3Fhsc="-2"),
            self.source_date,
            1,
        )

        cleaned_row = build_cleaned_seoul_weather_row(raw_row)

        self.assertFalse(cleaned_row["is_valid"])
        self.assertIn("precipitation_mm is negative", cleaned_row["validation_message"])
        self.assertIn("humidity_pct is outside 0..100", cleaned_row["validation_message"])
        self.assertIn("wind_speed_mps is negative", cleaned_row["validation_message"])
        self.assertIn("snowfall_cm is negative", cleaned_row["validation_message"])

    def test_requires_exact_hour_and_matching_source_date(self) -> None:
        raw_row = transform_seoul_weather_row(
            _source_row(tm="2026-08-01 00:30"),
            self.source_date,
            1,
        )

        cleaned_row = build_cleaned_seoul_weather_row(raw_row)

        self.assertFalse(cleaned_row["is_valid"])
        self.assertIsNone(cleaned_row["weather_at"])

    def test_builds_stable_station_hour_key(self) -> None:
        first_row = transform_seoul_weather_row(
            _source_row(),
            self.source_date,
            1,
        )
        repeated_row = transform_seoul_weather_row(
            _source_row(),
            self.source_date,
            9,
        )

        self.assertEqual(
            first_row["source_observation_key"],
            repeated_row["source_observation_key"],
        )


def _source_row(**overrides: str) -> dict[str, str]:
    row = {
        "tm": "2026-08-01 00:00",
        "stnId": "108",
        "stnNm": "Seoul",
        "ta": "25.1",
        "rn": "",
        "hm": "70",
        "ws": "1.2",
        "hr3Fhsc": "",
        "dmstMtphNo": "",
    }
    row.update(overrides)
    return row
