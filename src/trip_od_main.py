from __future__ import annotations

import argparse
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Sequence

from src.collectors.bike_trip_od_collector import (
    BikeTripOdSourceBatch,
    fetch_bike_trip_od_daily_batch,
    iter_bike_trip_od_monthly_batches,
)
from src.config.settings import Settings, get_settings
from src.loaders.bike_trip_od_loader import (
    insert_cleaned_bike_trip_od_rows,
    insert_raw_bike_trip_od_rows,
    refresh_station_demand_5min,
)
from src.transforms.bike_trip_od_transformer import (
    build_cleaned_bike_trip_od_rows,
    transform_bike_trip_od_rows,
)


@dataclass(frozen=True)
class BikeTripOdRunResult:
    source_file_date: date
    collected_rows: int
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int


@dataclass(frozen=True)
class BikeTripOdMonthlyRunResult:
    target_month: date
    processed_days: int
    collected_rows: int
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int


def run_bike_trip_od_pipeline(
    source_file_date: date,
    settings: Settings,
) -> BikeTripOdRunResult:
    source_batch = fetch_bike_trip_od_daily_batch(
        target_date=source_file_date,
        timeout=settings.trip_od_request_timeout_seconds,
    )
    return _run_source_batch(source_batch, settings)


def run_bike_trip_od_monthly_backfill(
    target_month: date,
    settings: Settings,
) -> BikeTripOdMonthlyRunResult:
    results: list[BikeTripOdRunResult] = []

    for source_batch in iter_bike_trip_od_monthly_batches(
        target_month=target_month,
        timeout=settings.trip_od_request_timeout_seconds,
    ):
        result = _run_source_batch(source_batch, settings)
        results.append(result)
        _print_daily_result(result)

    return BikeTripOdMonthlyRunResult(
        target_month=target_month.replace(day=1),
        processed_days=len(results),
        collected_rows=sum(result.collected_rows for result in results),
        raw_inserted_rows=sum(result.raw_inserted_rows for result in results),
        staging_inserted_rows=sum(result.staging_inserted_rows for result in results),
        mart_rows=sum(result.mart_rows for result in results),
    )


def default_source_file_date(delay_days: int) -> date:
    return date.today() - timedelta(days=delay_days)


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _parse_arguments(argv)
    settings = get_settings()

    if arguments.month or arguments.start_month:
        for target_month in _resolve_target_months(arguments):
            result = run_bike_trip_od_monthly_backfill(target_month, settings)
            _print_monthly_result(result)
        return

    for source_file_date in _resolve_target_dates(arguments, settings.trip_od_delay_days):
        _print_daily_result(run_bike_trip_od_pipeline(source_file_date, settings))


def _run_source_batch(
    source_batch: BikeTripOdSourceBatch,
    settings: Settings,
) -> BikeTripOdRunResult:
    raw_rows = transform_bike_trip_od_rows(
        source_rows=source_batch.rows,
        source_file_date=source_batch.source_file_date,
        source_file_name=source_batch.source_file_name,
    )
    cleaned_rows = build_cleaned_bike_trip_od_rows(raw_rows)

    raw_inserted_rows = insert_raw_bike_trip_od_rows(
        database_url=settings.database_url,
        rows=raw_rows,
    )
    staging_inserted_rows = insert_cleaned_bike_trip_od_rows(
        database_url=settings.database_url,
        rows=cleaned_rows,
    )
    mart_rows = refresh_station_demand_5min(
        database_url=settings.database_url,
        source_file_date=source_batch.source_file_date,
    )

    return BikeTripOdRunResult(
        source_file_date=source_batch.source_file_date,
        collected_rows=len(source_batch.rows),
        raw_inserted_rows=raw_inserted_rows,
        staging_inserted_rows=staging_inserted_rows,
        mart_rows=mart_rows,
    )


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load Seoul bike trip origin/destination daily or monthly source files."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--date", type=_parse_date, help="Single daily source date: YYYY-MM-DD")
    group.add_argument(
        "--start-date",
        type=_parse_date,
        help="First daily source date for backfill: YYYY-MM-DD",
    )
    group.add_argument("--month", type=_parse_month, help="Single monthly source file: YYYY-MM")
    group.add_argument(
        "--start-month",
        type=_parse_month,
        help="First monthly source file for backfill: YYYY-MM",
    )
    parser.add_argument(
        "--end-date",
        type=_parse_date,
        help="Last daily source date for backfill: YYYY-MM-DD",
    )
    parser.add_argument(
        "--end-month",
        type=_parse_month,
        help="Last monthly source file for backfill: YYYY-MM",
    )
    arguments = parser.parse_args(argv)

    _validate_arguments(parser, arguments)
    return arguments


def _validate_arguments(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    if arguments.end_date and not arguments.start_date:
        parser.error("--end-date requires --start-date.")
    if arguments.start_date and not arguments.end_date:
        parser.error("--start-date requires --end-date.")
    if arguments.start_date and arguments.end_date < arguments.start_date:
        parser.error("--end-date must not be earlier than --start-date.")
    if arguments.end_month and not arguments.start_month:
        parser.error("--end-month requires --start-month.")
    if arguments.start_month and not arguments.end_month:
        parser.error("--start-month requires --end-month.")
    if arguments.start_month and arguments.end_month < arguments.start_month:
        parser.error("--end-month must not be earlier than --start-month.")
    if arguments.end_date and (arguments.month or arguments.start_month):
        parser.error("Daily and monthly backfill options cannot be combined.")
    if arguments.end_month and (arguments.date or arguments.start_date):
        parser.error("Daily and monthly backfill options cannot be combined.")


def _resolve_target_dates(
    arguments: argparse.Namespace,
    delay_days: int,
) -> list[date]:
    if arguments.date:
        return [arguments.date]
    if arguments.start_date and arguments.end_date:
        return list(_date_range(arguments.start_date, arguments.end_date))

    return [default_source_file_date(delay_days)]


def _resolve_target_months(arguments: argparse.Namespace) -> list[date]:
    if arguments.month:
        return [arguments.month]
    if arguments.start_month and arguments.end_month:
        return list(_month_range(arguments.start_month, arguments.end_month))

    return []


def _date_range(start_date: date, end_date: date) -> Iterator[date]:
    current_date = start_date
    while current_date <= end_date:
        yield current_date
        current_date += timedelta(days=1)


def _month_range(start_month: date, end_month: date) -> Iterator[date]:
    current_month = start_month.replace(day=1)
    while current_month <= end_month:
        yield current_month
        current_month = _next_month(current_month)


def _next_month(value: date) -> date:
    if value.month == 12:
        return value.replace(year=value.year + 1, month=1)
    return value.replace(month=value.month + 1)


def _print_daily_result(result: BikeTripOdRunResult) -> None:
    print(f"Source file date: {result.source_file_date.isoformat()}")
    print(f"Collected rows: {result.collected_rows}")
    print(f"Raw inserted rows: {result.raw_inserted_rows}")
    print(f"Staging inserted rows: {result.staging_inserted_rows}")
    print(f"Mart station demand rows: {result.mart_rows}")


def _print_monthly_result(result: BikeTripOdMonthlyRunResult) -> None:
    print(f"Monthly source: {result.target_month:%Y-%m}")
    print(f"Processed days: {result.processed_days}")
    print(f"Collected rows: {result.collected_rows}")
    print(f"Raw inserted rows: {result.raw_inserted_rows}")
    print(f"Staging inserted rows: {result.staging_inserted_rows}")
    print(f"Mart station demand rows: {result.mart_rows}")


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD format.") from exc


def _parse_month(value: str) -> date:
    try:
        return date.fromisoformat(f"{value}-01")
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use YYYY-MM format.") from exc


if __name__ == "__main__":
    main()
