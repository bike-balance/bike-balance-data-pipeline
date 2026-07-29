from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Sequence

from src.collectors.bike_trip_od_collector import (
    build_bike_trip_od_source_file_name,
    fetch_bike_trip_od_rows,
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


def run_bike_trip_od_pipeline(
    source_file_date: date,
    settings: Settings,
) -> BikeTripOdRunResult:
    source_rows = fetch_bike_trip_od_rows(
        target_date=source_file_date,
        timeout=settings.trip_od_request_timeout_seconds,
    )
    source_file_name = build_bike_trip_od_source_file_name(source_file_date)
    raw_rows = transform_bike_trip_od_rows(
        source_rows=source_rows,
        source_file_date=source_file_date,
        source_file_name=source_file_name,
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
        source_file_date=source_file_date,
    )

    return BikeTripOdRunResult(
        source_file_date=source_file_date,
        collected_rows=len(source_rows),
        raw_inserted_rows=raw_inserted_rows,
        staging_inserted_rows=staging_inserted_rows,
        mart_rows=mart_rows,
    )


def default_source_file_date(delay_days: int) -> date:
    return date.today() - timedelta(days=delay_days)


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _parse_arguments(argv)
    settings = get_settings()
    target_dates = _resolve_target_dates(arguments, settings.trip_od_delay_days)

    for source_file_date in target_dates:
        result = run_bike_trip_od_pipeline(source_file_date, settings)
        print(f"Source file date: {result.source_file_date.isoformat()}")
        print(f"Collected rows: {result.collected_rows}")
        print(f"Raw inserted rows: {result.raw_inserted_rows}")
        print(f"Staging inserted rows: {result.staging_inserted_rows}")
        print(f"Mart station demand rows: {result.mart_rows}")


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load Seoul bike trip origin/destination data for one or more dates."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--date", type=_parse_date, help="Single source file date: YYYY-MM-DD")
    group.add_argument(
        "--start-date",
        type=_parse_date,
        help="First source file date for manual backfill: YYYY-MM-DD",
    )
    parser.add_argument(
        "--end-date",
        type=_parse_date,
        help="Last source file date for manual backfill: YYYY-MM-DD",
    )
    arguments = parser.parse_args(argv)

    if arguments.end_date and not arguments.start_date:
        parser.error("--end-date requires --start-date.")
    if arguments.start_date and not arguments.end_date:
        parser.error("--start-date requires --end-date.")
    if arguments.start_date and arguments.end_date < arguments.start_date:
        parser.error("--end-date must not be earlier than --start-date.")

    return arguments


def _resolve_target_dates(
    arguments: argparse.Namespace,
    delay_days: int,
) -> list[date]:
    if arguments.date:
        return [arguments.date]
    if arguments.start_date and arguments.end_date:
        return list(_date_range(arguments.start_date, arguments.end_date))

    return [default_source_file_date(delay_days)]


def _date_range(start_date: date, end_date: date):
    current_date = start_date
    while current_date <= end_date:
        yield current_date
        current_date += timedelta(days=1)


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD format.") from exc


if __name__ == "__main__":
    main()
