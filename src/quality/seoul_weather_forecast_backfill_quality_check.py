from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import get_settings


@dataclass(frozen=True)
class ForecastBackfillQualitySummary:
    metrics: dict[str, object]
    invalid_messages: list[tuple[str, int]]
    invalid_values: list[dict[str, object]]


def inspect_forecast_backfill_quality(
    database_url: str,
    start_forecast_issued_at: datetime,
    end_forecast_issued_at: datetime,
    grid_x: int,
    grid_y: int,
) -> ForecastBackfillQualitySummary:
    parameters = {
        "start_forecast_issued_at": start_forecast_issued_at,
        "end_forecast_issued_at": end_forecast_issued_at,
        "grid_x": grid_x,
        "grid_y": grid_y,
    }
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            metrics = dict(
                connection.execute(SUMMARY_SQL, parameters).mappings().one()
            )
            invalid_messages = [
                (str(row.validation_message), int(row.row_count))
                for row in connection.execute(INVALID_MESSAGE_SQL, parameters)
            ]
            invalid_values = [
                dict(row)
                for row in connection.execute(
                    INVALID_VALUE_SQL,
                    parameters,
                ).mappings()
            ]
    except SQLAlchemyError as exc:
        raise RuntimeError(
            f"Failed to inspect Seoul weather forecast backfill quality. {exc}"
        ) from exc
    finally:
        engine.dispose()

    return ForecastBackfillQualitySummary(
        metrics=metrics,
        invalid_messages=invalid_messages,
        invalid_values=invalid_values,
    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Inspect a loaded KMA forecast fileset issue-time range."
    )
    parser.add_argument("--start-issued-at", type=datetime.fromisoformat, required=True)
    parser.add_argument("--end-issued-at", type=datetime.fromisoformat, required=True)
    arguments = parser.parse_args(argv)
    if arguments.end_issued_at < arguments.start_issued_at:
        parser.error("--end-issued-at must not be earlier than --start-issued-at.")

    settings = get_settings()
    summary = inspect_forecast_backfill_quality(
        database_url=settings.database_url,
        start_forecast_issued_at=arguments.start_issued_at.replace(tzinfo=None),
        end_forecast_issued_at=arguments.end_issued_at.replace(tzinfo=None),
        grid_x=settings.kma_forecast_grid_x,
        grid_y=settings.kma_forecast_grid_y,
    )

    for name, value in summary.metrics.items():
        print(f"{name}: {value}")
    print("Invalid source values:")
    if not summary.invalid_messages:
        print("  none")
    for message, row_count in summary.invalid_messages:
        print(f"  {message}: {row_count}")
    print("Invalid source value details:")
    if not summary.invalid_values:
        print("  none")
    for invalid_value in summary.invalid_values:
        print(
            "  "
            f"category={invalid_value['category']}, "
            f"value={invalid_value['forecast_value_raw']}, "
            f"rows={invalid_value['row_count']}, "
            f"issue_range={invalid_value['first_issue']}"
            f" ~ {invalid_value['last_issue']}, "
            f"target_range={invalid_value['first_target']}"
            f" ~ {invalid_value['last_target']}"
        )

    failed_checks = _failed_checks(summary.metrics)
    if failed_checks:
        raise RuntimeError(
            "Forecast backfill quality checks failed: " + ", ".join(failed_checks)
        )


def _failed_checks(metrics: dict[str, object]) -> list[str]:
    checks = {
        "raw_rows": int(metrics["raw_rows"]) > 0,
        "staging_rows_match_raw": metrics["staging_rows"] == metrics["raw_rows"],
        "staging_raw_value_mismatches": (
            int(metrics["staging_raw_value_mismatches"]) == 0
        ),
        "mart_rows": int(metrics["mart_rows"]) > 0,
        "duplicate_raw_keys": int(metrics["duplicate_raw_keys"]) == 0,
        "duplicate_mart_keys": int(metrics["duplicate_mart_keys"]) == 0,
        "null_issue_times": int(metrics["null_issue_times"]) == 0,
        "null_target_times": int(metrics["null_target_times"]) == 0,
        "invalid_time_order": int(metrics["invalid_time_order"]) == 0,
        "out_of_range_values": int(metrics["out_of_range_values"]) == 0,
    }
    return [name for name, passed in checks.items() if not passed]


SUMMARY_SQL = text(
    """
    WITH raw_scope AS (
        SELECT *
        FROM raw.seoul_weather_forecast_snapshot
        WHERE requested_forecast_issued_at BETWEEN
            :start_forecast_issued_at AND :end_forecast_issued_at
    ),
    staging_scope AS (
        SELECT staged.*, raw_forecast.forecast_value_raw
        FROM staging.seoul_weather_forecast_cleaned AS staged
        JOIN raw_scope AS raw_forecast ON raw_forecast.id = staged.raw_id
    ),
    mart_scope AS (
        SELECT *
        FROM mart.seoul_weather_forecast_hourly
        WHERE forecast_issued_at BETWEEN
            :start_forecast_issued_at AND :end_forecast_issued_at
          AND grid_x = :grid_x
          AND grid_y = :grid_y
    ),
    forecast_versions AS (
        SELECT forecast_at, COUNT(DISTINCT forecast_issued_at) AS version_count
        FROM mart_scope
        GROUP BY forecast_at
    )
    SELECT
        (SELECT COUNT(*) FROM raw_scope) AS raw_rows,
        (SELECT COUNT(*) FROM staging_scope) AS staging_rows,
        (SELECT COUNT(*) FROM staging_scope WHERE is_valid = FALSE) AS invalid_rows,
        (SELECT COUNT(*) FROM staging_scope WHERE
            normalized_value_text IS DISTINCT FROM forecast_value_raw
        ) AS staging_raw_value_mismatches,
        (SELECT COUNT(*) FROM mart_scope) AS mart_rows,
        (SELECT MIN(forecast_issued_at) FROM mart_scope) AS min_forecast_issued_at,
        (SELECT MAX(forecast_issued_at) FROM mart_scope) AS max_forecast_issued_at,
        (SELECT MIN(forecast_at) FROM mart_scope) AS min_forecast_at,
        (SELECT MAX(forecast_at) FROM mart_scope) AS max_forecast_at,
        (SELECT COUNT(*) FROM (
            SELECT source_forecast_key
            FROM raw_scope
            GROUP BY source_forecast_key
            HAVING COUNT(*) > 1
        ) AS duplicate_raw) AS duplicate_raw_keys,
        (SELECT COUNT(*) FROM (
            SELECT grid_x, grid_y, forecast_issued_at, forecast_at
            FROM mart_scope
            GROUP BY grid_x, grid_y, forecast_issued_at, forecast_at
            HAVING COUNT(*) > 1
        ) AS duplicate_mart) AS duplicate_mart_keys,
        (SELECT COUNT(*) FROM staging_scope WHERE forecast_issued_at IS NULL)
            AS null_issue_times,
        (SELECT COUNT(*) FROM staging_scope WHERE forecast_at IS NULL)
            AS null_target_times,
        (SELECT COUNT(*) FROM mart_scope WHERE forecast_at <= forecast_issued_at)
            AS invalid_time_order,
        (SELECT COUNT(*) FROM mart_scope WHERE
            precipitation_mm < 0
            OR humidity_pct NOT BETWEEN 0 AND 100
            OR wind_speed_mps < 0
            OR snowfall_cm < 0
        ) AS out_of_range_values,
        (SELECT COUNT(*) FROM mart_scope WHERE temperature_c IS NULL)
            AS null_temperature_rows,
        (SELECT COUNT(*) FROM mart_scope WHERE precipitation_mm IS NULL)
            AS null_precipitation_rows,
        (SELECT COUNT(*) FROM mart_scope WHERE humidity_pct IS NULL)
            AS null_humidity_rows,
        (SELECT COUNT(*) FROM mart_scope WHERE wind_speed_mps IS NULL)
            AS null_wind_rows,
        (SELECT COUNT(*) FROM mart_scope WHERE snowfall_cm IS NULL)
            AS null_snowfall_rows,
        (SELECT MIN(source_category_count) FROM mart_scope)
            AS min_source_category_count,
        (SELECT MAX(source_category_count) FROM mart_scope)
            AS max_source_category_count,
        (SELECT MIN(version_count) FROM forecast_versions)
            AS min_versions_per_forecast_at,
        (SELECT MAX(version_count) FROM forecast_versions)
            AS max_versions_per_forecast_at,
        (SELECT ROUND(AVG(version_count), 2) FROM forecast_versions)
            AS avg_versions_per_forecast_at
    """
)

INVALID_MESSAGE_SQL = text(
    """
    SELECT
        COALESCE(staged.validation_message, 'missing validation message')
            AS validation_message,
        COUNT(*) AS row_count
    FROM staging.seoul_weather_forecast_cleaned AS staged
    JOIN raw.seoul_weather_forecast_snapshot AS raw_forecast
        ON raw_forecast.id = staged.raw_id
    WHERE raw_forecast.requested_forecast_issued_at BETWEEN
        :start_forecast_issued_at AND :end_forecast_issued_at
      AND staged.is_valid = FALSE
    GROUP BY staged.validation_message
    ORDER BY row_count DESC, validation_message
    """
)

INVALID_VALUE_SQL = text(
    """
    SELECT
        staged.category,
        raw_forecast.forecast_value_raw,
        COUNT(*) AS row_count,
        MIN(staged.forecast_issued_at) AS first_issue,
        MAX(staged.forecast_issued_at) AS last_issue,
        MIN(staged.forecast_at) AS first_target,
        MAX(staged.forecast_at) AS last_target
    FROM staging.seoul_weather_forecast_cleaned AS staged
    JOIN raw.seoul_weather_forecast_snapshot AS raw_forecast
        ON raw_forecast.id = staged.raw_id
    WHERE raw_forecast.requested_forecast_issued_at BETWEEN
        :start_forecast_issued_at AND :end_forecast_issued_at
      AND staged.is_valid = FALSE
    GROUP BY staged.category, raw_forecast.forecast_value_raw
    ORDER BY staged.category, row_count DESC, raw_forecast.forecast_value_raw
    """
)


if __name__ == "__main__":
    main()
