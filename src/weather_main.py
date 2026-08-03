from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from src.collectors.seoul_weather_collector import fetch_seoul_weather_rows
from src.config.settings import Settings, get_settings
from src.loaders.seoul_weather_loader import load_seoul_weather_rows
from src.transforms.seoul_weather_transformer import (
    build_cleaned_seoul_weather_rows,
    transform_seoul_weather_rows,
)


@dataclass(frozen=True)
class SeoulWeatherRunResult:
    source_date: date
    collected_rows: int
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int


def run_seoul_weather_pipeline(
    source_date: date,
    settings: Settings,
) -> SeoulWeatherRunResult:
    source_rows = fetch_seoul_weather_rows(
        api_key=settings.kma_asos_api_key,
        base_url=settings.kma_asos_api_base_url,
        station_id=settings.kma_asos_station_id,
        target_date=source_date,
        timeout=settings.weather_request_timeout_seconds,
    )
    raw_rows = transform_seoul_weather_rows(source_rows, source_date)
    cleaned_rows = build_cleaned_seoul_weather_rows(raw_rows)
    load_result = load_seoul_weather_rows(
        database_url=settings.database_url,
        raw_rows=raw_rows,
        cleaned_rows=cleaned_rows,
        source_date=source_date,
        weather_station_id=settings.kma_asos_station_id,
    )

    return SeoulWeatherRunResult(
        source_date=source_date,
        collected_rows=len(source_rows),
        raw_inserted_rows=load_result.raw_inserted_rows,
        staging_inserted_rows=load_result.staging_inserted_rows,
        mart_rows=load_result.mart_rows,
    )


def default_weather_source_date() -> date:
    return date.today() - timedelta(days=1)


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _parse_arguments(argv)
    settings = get_settings()

    for source_date in _resolve_target_dates(arguments):
        result = run_seoul_weather_pipeline(source_date, settings)
        _print_result(result)


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load KMA ASOS Seoul hourly observed weather data."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--date", type=_parse_date, help="Single source date: YYYY-MM-DD")
    group.add_argument(
        "--start-date",
        type=_parse_date,
        help="First source date for backfill: YYYY-MM-DD",
    )
    parser.add_argument(
        "--end-date",
        type=_parse_date,
        help="Last source date for backfill: YYYY-MM-DD",
    )
    arguments = parser.parse_args(argv)

    if arguments.end_date and not arguments.start_date:
        parser.error("--end-date requires --start-date.")
    if arguments.start_date and not arguments.end_date:
        parser.error("--start-date requires --end-date.")
    if arguments.start_date and arguments.end_date < arguments.start_date:
        parser.error("--end-date must not be earlier than --start-date.")

    return arguments


def _resolve_target_dates(arguments: argparse.Namespace) -> list[date]:
    if arguments.date:
        return [arguments.date]
    if arguments.start_date and arguments.end_date:
        return list(_date_range(arguments.start_date, arguments.end_date))
    return [default_weather_source_date()]


def _date_range(start_date: date, end_date: date) -> Iterator[date]:
    current_date = start_date
    while current_date <= end_date:
        yield current_date
        current_date += timedelta(days=1)


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD format.") from exc


def _print_result(result: SeoulWeatherRunResult) -> None:
    print(f"Source date: {result.source_date.isoformat()}")
    print(f"Collected rows: {result.collected_rows}")
    print(f"Raw inserted rows: {result.raw_inserted_rows}")
    print(f"Staging inserted rows: {result.staging_inserted_rows}")
    print(f"Mart weather rows: {result.mart_rows}")


if __name__ == "__main__":
    main()
