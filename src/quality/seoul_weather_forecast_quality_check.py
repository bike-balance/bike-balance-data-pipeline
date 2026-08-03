from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import get_settings


@dataclass(frozen=True)
class QualityCheckResult:
    name: str
    passed: bool
    message: str


def run_quality_checks(
    database_url: str,
    forecast_issued_at: datetime | None,
    grid_x: int,
    grid_y: int,
) -> tuple[datetime, list[QualityCheckResult]]:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            resolved_issue_at = forecast_issued_at or connection.execute(
                LATEST_ISSUE_AT_SQL,
                {"grid_x": grid_x, "grid_y": grid_y},
            ).scalar_one_or_none()
            if resolved_issue_at is None:
                raise RuntimeError("No Seoul weather forecast snapshot is available.")

            parameters = {
                "forecast_issued_at": resolved_issue_at,
                "grid_x": grid_x,
                "grid_y": grid_y,
            }
            raw_count = _scalar(connection, RAW_COUNT_SQL, parameters)
            staging_count = _scalar(connection, STAGING_COUNT_SQL, parameters)
            mart_count = _scalar(connection, MART_COUNT_SQL, parameters)
            raw_target_count = _scalar(connection, RAW_TARGET_COUNT_SQL, parameters)
            duplicate_raw_count = _scalar(
                connection,
                DUPLICATE_RAW_COUNT_SQL,
                parameters,
            )
            unstaged_count = _scalar(connection, UNSTAGED_COUNT_SQL, parameters)
            invalid_count = _scalar(connection, INVALID_COUNT_SQL, parameters)
            invalid_time_order_count = _scalar(
                connection,
                INVALID_TIME_ORDER_COUNT_SQL,
                parameters,
            )
            out_of_range_count = _scalar(
                connection,
                OUT_OF_RANGE_COUNT_SQL,
                parameters,
            )
            invented_zero_amount_count = _scalar(
                connection,
                INVENTED_ZERO_AMOUNT_COUNT_SQL,
                parameters,
            )
    except SQLAlchemyError as exc:
        raise RuntimeError(
            f"Failed to run Seoul weather forecast quality checks. {exc}"
        ) from exc
    finally:
        engine.dispose()

    results = [
        _expect_positive("raw has rows", raw_count),
        _expect_equal("staging rows match raw rows", staging_count, raw_count),
        _expect_positive("mart has forecast hours", mart_count),
        _expect_equal("mart hours match raw target hours", mart_count, raw_target_count),
        _expect_zero("raw duplicate category snapshots", duplicate_raw_count),
        _expect_zero("raw rows not moved to staging", unstaged_count),
        _expect_zero("staging invalid rows", invalid_count),
        _expect_zero("forecast targets at or before issue time", invalid_time_order_count),
        _expect_zero("out-of-range forecast values", out_of_range_count),
        _expect_zero(
            "zero amounts created from missing source values",
            invented_zero_amount_count,
        ),
    ]
    return resolved_issue_at, results


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Check Seoul hourly weather forecast snapshot quality."
    )
    parser.add_argument(
        "--issued-at",
        type=datetime.fromisoformat,
        help="KST issue time: YYYY-MM-DDTHH:00. Defaults to latest loaded issue.",
    )
    arguments = parser.parse_args(argv)
    settings = get_settings()

    issued_at, results = run_quality_checks(
        database_url=settings.database_url,
        forecast_issued_at=(
            arguments.issued_at.replace(tzinfo=None)
            if arguments.issued_at
            else None
        ),
        grid_x=settings.kma_forecast_grid_x,
        grid_y=settings.kma_forecast_grid_y,
    )

    print(f"Forecast issued at: {issued_at.isoformat(sep=' ')}")
    failed_results = [result for result in results if not result.passed]
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        print(f"[{status}] {result.name}: {result.message}")

    if failed_results:
        failed_names = ", ".join(result.name for result in failed_results)
        raise RuntimeError(
            f"Seoul weather forecast quality checks failed: {failed_names}"
        )

    print("Seoul hourly weather forecast quality checks passed.")


LATEST_ISSUE_AT_SQL = text(
    """
    SELECT MAX(forecast_issued_at)
    FROM mart.seoul_weather_forecast_hourly
    WHERE grid_x = :grid_x
      AND grid_y = :grid_y
    """
)

RAW_COUNT_SQL = """
    SELECT COUNT(*)
    FROM raw.seoul_weather_forecast_snapshot
    WHERE requested_forecast_issued_at = :forecast_issued_at
"""

STAGING_COUNT_SQL = """
    SELECT COUNT(*)
    FROM staging.seoul_weather_forecast_cleaned AS staged
    JOIN raw.seoul_weather_forecast_snapshot AS raw_forecast
        ON raw_forecast.id = staged.raw_id
    WHERE raw_forecast.requested_forecast_issued_at = :forecast_issued_at
"""

MART_COUNT_SQL = """
    SELECT COUNT(*)
    FROM mart.seoul_weather_forecast_hourly
    WHERE forecast_issued_at = :forecast_issued_at
      AND grid_x = :grid_x
      AND grid_y = :grid_y
"""

RAW_TARGET_COUNT_SQL = """
    SELECT COUNT(*)
    FROM (
        SELECT forecast_date_raw, forecast_time_raw, grid_x_raw, grid_y_raw
        FROM raw.seoul_weather_forecast_snapshot
        WHERE requested_forecast_issued_at = :forecast_issued_at
        GROUP BY forecast_date_raw, forecast_time_raw, grid_x_raw, grid_y_raw
    ) AS raw_targets
"""

DUPLICATE_RAW_COUNT_SQL = """
    SELECT COUNT(*)
    FROM (
        SELECT source_forecast_key
        FROM raw.seoul_weather_forecast_snapshot
        WHERE requested_forecast_issued_at = :forecast_issued_at
        GROUP BY source_forecast_key
        HAVING COUNT(*) > 1
    ) AS duplicate_rows
"""

UNSTAGED_COUNT_SQL = """
    SELECT COUNT(*)
    FROM raw.seoul_weather_forecast_snapshot AS raw_forecast
    LEFT JOIN staging.seoul_weather_forecast_cleaned AS staged
        ON staged.raw_id = raw_forecast.id
    WHERE raw_forecast.requested_forecast_issued_at = :forecast_issued_at
      AND staged.id IS NULL
"""

INVALID_COUNT_SQL = """
    SELECT COUNT(*)
    FROM staging.seoul_weather_forecast_cleaned AS staged
    WHERE staged.forecast_issued_at = :forecast_issued_at
      AND staged.grid_x = :grid_x
      AND staged.grid_y = :grid_y
      AND staged.is_valid = FALSE
"""

INVALID_TIME_ORDER_COUNT_SQL = """
    SELECT COUNT(*)
    FROM mart.seoul_weather_forecast_hourly
    WHERE forecast_issued_at = :forecast_issued_at
      AND grid_x = :grid_x
      AND grid_y = :grid_y
      AND forecast_at <= forecast_issued_at
"""

OUT_OF_RANGE_COUNT_SQL = """
    SELECT COUNT(*)
    FROM mart.seoul_weather_forecast_hourly
    WHERE forecast_issued_at = :forecast_issued_at
      AND grid_x = :grid_x
      AND grid_y = :grid_y
      AND (
          precipitation_mm < 0
          OR precipitation_probability_pct NOT BETWEEN 0 AND 100
          OR humidity_pct NOT BETWEEN 0 AND 100
          OR wind_speed_mps < 0
          OR snowfall_cm < 0
      )
"""

INVENTED_ZERO_AMOUNT_COUNT_SQL = """
    SELECT COUNT(*)
    FROM mart.seoul_weather_forecast_hourly
    WHERE forecast_issued_at = :forecast_issued_at
      AND grid_x = :grid_x
      AND grid_y = :grid_y
      AND (
          (precipitation_value_raw IS NULL AND precipitation_mm IS NOT NULL)
          OR (snowfall_value_raw IS NULL AND snowfall_cm IS NOT NULL)
      )
"""


def _scalar(connection, query: str, parameters: dict[str, object]) -> int:
    return int(connection.execute(text(query), parameters).scalar_one())


def _expect_positive(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(name=name, passed=value > 0, message=f"value={value}")


def _expect_zero(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(name=name, passed=value == 0, message=f"value={value}")


def _expect_equal(name: str, actual: int, expected: int) -> QualityCheckResult:
    return QualityCheckResult(
        name=name,
        passed=actual == expected,
        message=f"actual={actual}, expected={expected}",
    )


if __name__ == "__main__":
    main()
