from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import get_settings
from src.trip_od_main import default_source_file_date


@dataclass(frozen=True)
class QualityCheckResult:
    name: str
    passed: bool
    message: str


def run_quality_checks(
    database_url: str,
    source_file_date: date,
) -> list[QualityCheckResult]:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            raw_count = _count_raw_rows(connection, source_file_date)
            staging_count = _count_staging_rows(connection, source_file_date)
            mart_count = _count_mart_rows(connection, source_file_date)
            demand_time_count = _count_distinct_demand_times(
                connection,
                source_file_date,
            )
            duplicate_count = _count_raw_duplicates(connection, source_file_date)
            unstaged_count = _count_raw_not_staged(connection, source_file_date)
            negative_count = _count_negative_passengers(connection, source_file_date)
            null_key_count = _count_valid_rows_with_null_keys(connection, source_file_date)
            invalid_count = _count_invalid_staging_rows(connection, source_file_date)
            mart_formula_gap = _count_invalid_mart_net_change(connection, source_file_date)
            mart_aggregate_gap = _count_mart_aggregate_gap(connection, source_file_date)
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to run bike trip OD quality checks. {exc}") from exc

    return [
        _expect_positive("raw has rows", raw_count),
        _expect_positive("staging has rows", staging_count),
        _expect_positive("mart has rows", mart_count),
        _expect_equal("mart has 288 demand times", demand_time_count, 288),
        _expect_zero("raw duplicate source rows", duplicate_count),
        _expect_zero("raw rows not moved to staging", unstaged_count),
        _expect_zero("staging negative passenger counts", negative_count),
        _expect_zero("valid staging rows with null key values", null_key_count),
        _expect_zero("staging invalid rows", invalid_count),
        _expect_zero("mart net bike change formula gaps", mart_formula_gap),
        _expect_zero("mart rental and return aggregate gaps", mart_aggregate_gap),
    ]


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Check bike trip OD data quality.")
    parser.add_argument("--date", type=_parse_date, help="Source file date: YYYY-MM-DD")
    arguments = parser.parse_args(argv)
    settings = get_settings()
    source_file_date = arguments.date or default_source_file_date(
        settings.trip_od_delay_days
    )
    results = run_quality_checks(settings.database_url, source_file_date)

    failed_results = [result for result in results if not result.passed]
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        print(f"[{status}] {result.name}: {result.message}")

    if failed_results:
        failed_names = ", ".join(result.name for result in failed_results)
        raise RuntimeError(f"Bike trip OD quality checks failed: {failed_names}")

    print("Bike trip OD quality checks passed.")


def _count_raw_rows(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM raw.bike_trip_od_5min
        WHERE source_file_date = :source_file_date
        """,
        source_file_date,
    )


def _count_staging_rows(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM staging.bike_trip_od_cleaned AS staged_trip
        JOIN raw.bike_trip_od_5min AS raw_trip
            ON raw_trip.id = staged_trip.raw_id
        WHERE raw_trip.source_file_date = :source_file_date
        """,
        source_file_date,
    )


def _count_mart_rows(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM mart.station_demand_5min
        WHERE demand_at >= CAST(:source_file_date AS DATE)
          AND demand_at < CAST(:source_file_date AS DATE) + INTERVAL '1 day'
        """,
        source_file_date,
    )


def _count_raw_duplicates(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM (
            SELECT source_file_name, source_row_number
            FROM raw.bike_trip_od_5min
            WHERE source_file_date = :source_file_date
            GROUP BY source_file_name, source_row_number
            HAVING COUNT(*) > 1
        ) AS duplicates
        """,
        source_file_date,
    )


def _count_distinct_demand_times(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(DISTINCT demand_at)
        FROM mart.station_demand_5min
        WHERE demand_at >= CAST(:source_file_date AS DATE)
          AND demand_at < CAST(:source_file_date AS DATE) + INTERVAL '1 day'
        """,
        source_file_date,
    )


def _count_raw_not_staged(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM raw.bike_trip_od_5min AS raw_trip
        LEFT JOIN staging.bike_trip_od_cleaned AS staged_trip
            ON staged_trip.raw_id = raw_trip.id
        WHERE raw_trip.source_file_date = :source_file_date
          AND staged_trip.id IS NULL
        """,
        source_file_date,
    )


def _count_negative_passengers(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM staging.bike_trip_od_cleaned AS staged_trip
        JOIN raw.bike_trip_od_5min AS raw_trip
            ON raw_trip.id = staged_trip.raw_id
        WHERE raw_trip.source_file_date = :source_file_date
          AND staged_trip.passenger_count < 0
        """,
        source_file_date,
    )


def _count_valid_rows_with_null_keys(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM staging.bike_trip_od_cleaned AS staged_trip
        JOIN raw.bike_trip_od_5min AS raw_trip
            ON raw_trip.id = staged_trip.raw_id
        WHERE raw_trip.source_file_date = :source_file_date
          AND staged_trip.is_valid = TRUE
          AND (
              staged_trip.origin_station_id IS NULL
              OR staged_trip.destination_station_id IS NULL
              OR staged_trip.demand_at IS NULL
          )
        """,
        source_file_date,
    )


def _count_invalid_staging_rows(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM staging.bike_trip_od_cleaned AS staged_trip
        JOIN raw.bike_trip_od_5min AS raw_trip
            ON raw_trip.id = staged_trip.raw_id
        WHERE raw_trip.source_file_date = :source_file_date
          AND staged_trip.is_valid = FALSE
        """,
        source_file_date,
    )


def _count_invalid_mart_net_change(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM mart.station_demand_5min
        WHERE demand_at >= CAST(:source_file_date AS DATE)
          AND demand_at < CAST(:source_file_date AS DATE) + INTERVAL '1 day'
          AND net_bike_change <> return_count - rental_count
        """,
        source_file_date,
    )


def _count_mart_aggregate_gap(connection, source_file_date: date) -> int:
    return _scalar(
        connection,
        """
        WITH staging_totals AS (
            SELECT
                COALESCE(SUM(
                    CASE WHEN staged_trip.aggregation_type = 'departure'
                        THEN staged_trip.passenger_count ELSE 0 END
                ), 0) AS rental_count,
                COALESCE(SUM(
                    CASE WHEN staged_trip.aggregation_type = 'arrival'
                        THEN staged_trip.passenger_count ELSE 0 END
                ), 0) AS return_count
            FROM staging.bike_trip_od_cleaned AS staged_trip
            JOIN raw.bike_trip_od_5min AS raw_trip
                ON raw_trip.id = staged_trip.raw_id
            WHERE raw_trip.source_file_date = :source_file_date
              AND staged_trip.is_valid = TRUE
        ),
        mart_totals AS (
            SELECT
                COALESCE(SUM(rental_count), 0) AS rental_count,
                COALESCE(SUM(return_count), 0) AS return_count
            FROM mart.station_demand_5min
            WHERE demand_at >= CAST(:source_file_date AS DATE)
              AND demand_at < CAST(:source_file_date AS DATE) + INTERVAL '1 day'
        )
        SELECT ABS(staging_totals.rental_count - mart_totals.rental_count)
             + ABS(staging_totals.return_count - mart_totals.return_count)
        FROM staging_totals
        CROSS JOIN mart_totals
        """,
        source_file_date,
    )


def _scalar(connection, query: str, source_file_date: date) -> int:
    return int(
        connection.execute(
            text(query),
            {"source_file_date": source_file_date},
        ).scalar_one()
    )


def _expect_positive(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(name=name, passed=value > 0, message=f"value={value}")


def _expect_zero(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(name=name, passed=value == 0, message=f"value={value}")


def _expect_equal(name: str, value: int, expected: int) -> QualityCheckResult:
    return QualityCheckResult(
        name=name,
        passed=value == expected,
        message=f"value={value}, expected={expected}",
    )


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD format.") from exc


if __name__ == "__main__":
    main()
