from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import get_settings
from src.weather_main import default_weather_source_date


@dataclass(frozen=True)
class QualityCheckResult:
    name: str
    passed: bool
    message: str


def run_quality_checks(
    database_url: str,
    source_date: date,
    weather_station_id: str,
) -> list[QualityCheckResult]:
    engine = create_engine(database_url, pool_pre_ping=True)
    parameters = {
        "source_date": source_date,
        "weather_station_id": weather_station_id,
    }

    try:
        with engine.begin() as connection:
            raw_count = _scalar(connection, RAW_COUNT_SQL, parameters)
            staging_count = _scalar(connection, STAGING_COUNT_SQL, parameters)
            mart_count = _scalar(connection, MART_COUNT_SQL, parameters)
            duplicate_raw_count = _scalar(
                connection,
                DUPLICATE_RAW_COUNT_SQL,
                parameters,
            )
            unstaged_count = _scalar(connection, UNSTAGED_COUNT_SQL, parameters)
            invalid_count = _scalar(connection, INVALID_COUNT_SQL, parameters)
            missing_key_count = _scalar(
                connection,
                VALID_MISSING_KEY_COUNT_SQL,
                parameters,
            )
            out_of_range_count = _scalar(
                connection,
                OUT_OF_RANGE_COUNT_SQL,
                parameters,
            )
            missing_hour_count = _scalar(
                connection,
                MISSING_HOUR_COUNT_SQL,
                parameters,
            )
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to run Seoul weather quality checks. {exc}") from exc
    finally:
        engine.dispose()

    return [
        _expect_positive("raw has rows", raw_count),
        _expect_positive("staging has rows", staging_count),
        _expect_positive("mart has rows", mart_count),
        _expect_zero("raw duplicate station-hour rows", duplicate_raw_count),
        _expect_zero("raw rows not moved to staging", unstaged_count),
        _expect_zero("staging invalid rows", invalid_count),
        _expect_zero("valid rows with missing station or hour", missing_key_count),
        _expect_zero("out-of-range weather values", out_of_range_count),
        _expect_zero("missing hourly mart rows", missing_hour_count),
    ]


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Check Seoul hourly weather data quality.")
    parser.add_argument("--date", type=_parse_date, help="Source date: YYYY-MM-DD")
    arguments = parser.parse_args(argv)
    settings = get_settings()
    source_date = arguments.date or default_weather_source_date()
    results = run_quality_checks(
        database_url=settings.database_url,
        source_date=source_date,
        weather_station_id=settings.kma_asos_station_id,
    )

    failed_results = [result for result in results if not result.passed]
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        print(f"[{status}] {result.name}: {result.message}")

    if failed_results:
        failed_names = ", ".join(result.name for result in failed_results)
        raise RuntimeError(f"Seoul weather quality checks failed: {failed_names}")

    print("Seoul hourly weather quality checks passed.")


RAW_COUNT_SQL = """
    SELECT COUNT(*)
    FROM raw.seoul_weather_hourly
    WHERE source_date = :source_date
"""

STAGING_COUNT_SQL = """
    SELECT COUNT(*)
    FROM staging.seoul_weather_hourly_cleaned AS staged_weather
    JOIN raw.seoul_weather_hourly AS raw_weather
        ON raw_weather.id = staged_weather.raw_id
    WHERE raw_weather.source_date = :source_date
"""

MART_COUNT_SQL = """
    SELECT COUNT(*)
    FROM mart.seoul_weather_hourly
    WHERE weather_station_id = :weather_station_id
      AND weather_at >= CAST(:source_date AS DATE)
      AND weather_at < CAST(:source_date AS DATE) + INTERVAL '1 day'
"""

DUPLICATE_RAW_COUNT_SQL = """
    SELECT COUNT(*)
    FROM (
        SELECT weather_station_id_raw, weather_at_raw
        FROM raw.seoul_weather_hourly
        WHERE source_date = :source_date
        GROUP BY weather_station_id_raw, weather_at_raw
        HAVING COUNT(*) > 1
    ) AS duplicate_rows
"""

UNSTAGED_COUNT_SQL = """
    SELECT COUNT(*)
    FROM raw.seoul_weather_hourly AS raw_weather
    LEFT JOIN staging.seoul_weather_hourly_cleaned AS staged_weather
        ON staged_weather.raw_id = raw_weather.id
    WHERE raw_weather.source_date = :source_date
      AND staged_weather.id IS NULL
"""

INVALID_COUNT_SQL = """
    SELECT COUNT(*)
    FROM staging.seoul_weather_hourly_cleaned AS staged_weather
    JOIN raw.seoul_weather_hourly AS raw_weather
        ON raw_weather.id = staged_weather.raw_id
    WHERE raw_weather.source_date = :source_date
      AND staged_weather.is_valid = FALSE
"""

VALID_MISSING_KEY_COUNT_SQL = """
    SELECT COUNT(*)
    FROM staging.seoul_weather_hourly_cleaned AS staged_weather
    JOIN raw.seoul_weather_hourly AS raw_weather
        ON raw_weather.id = staged_weather.raw_id
    WHERE raw_weather.source_date = :source_date
      AND staged_weather.is_valid = TRUE
      AND (
          staged_weather.weather_station_id IS NULL
          OR staged_weather.weather_at IS NULL
      )
"""

OUT_OF_RANGE_COUNT_SQL = """
    SELECT COUNT(*)
    FROM staging.seoul_weather_hourly_cleaned AS staged_weather
    JOIN raw.seoul_weather_hourly AS raw_weather
        ON raw_weather.id = staged_weather.raw_id
    WHERE raw_weather.source_date = :source_date
      AND (
          staged_weather.precipitation_mm < 0
          OR staged_weather.humidity_pct NOT BETWEEN 0 AND 100
          OR staged_weather.wind_speed_mps < 0
          OR staged_weather.snowfall_cm < 0
      )
"""

MISSING_HOUR_COUNT_SQL = """
    WITH expected_hours AS (
        SELECT GENERATE_SERIES(
            CAST(:source_date AS DATE),
            CAST(:source_date AS DATE) + INTERVAL '23 hours',
            INTERVAL '1 hour'
        ) AS weather_at
    )
    SELECT COUNT(*)
    FROM expected_hours
    LEFT JOIN mart.seoul_weather_hourly AS mart_weather
        ON mart_weather.weather_station_id = :weather_station_id
       AND mart_weather.weather_at = expected_hours.weather_at
    WHERE mart_weather.weather_at IS NULL
"""


def _scalar(connection, query: str, parameters: dict[str, object]) -> int:
    return int(connection.execute(text(query), parameters).scalar_one())


def _expect_positive(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(name=name, passed=value > 0, message=f"value={value}")


def _expect_zero(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(name=name, passed=value == 0, message=f"value={value}")


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD format.") from exc


if __name__ == "__main__":
    main()
