from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from src.collectors.seoul_weather_forecast_collector import (
    FORECAST_ISSUE_HOURS,
    fetch_seoul_weather_forecast_rows,
)
from src.config.settings import Settings, get_settings
from src.loaders.seoul_weather_forecast_loader import (
    load_seoul_weather_forecast_rows,
)
from src.transforms.seoul_weather_forecast_transformer import (
    build_cleaned_seoul_weather_forecast_rows,
    transform_seoul_weather_forecast_rows,
)


SEOUL_TIMEZONE = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class SeoulWeatherForecastRunResult:
    forecast_issued_at: datetime
    collected_rows: int
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int


def run_seoul_weather_forecast_pipeline(
    forecast_issued_at: datetime,
    settings: Settings,
) -> SeoulWeatherForecastRunResult:
    source_rows = fetch_seoul_weather_forecast_rows(
        api_key=settings.kma_forecast_api_key,
        base_url=settings.kma_forecast_api_base_url,
        grid_x=settings.kma_forecast_grid_x,
        grid_y=settings.kma_forecast_grid_y,
        forecast_issued_at=forecast_issued_at,
        timeout=settings.forecast_request_timeout_seconds,
    )
    raw_rows = transform_seoul_weather_forecast_rows(
        source_rows,
        forecast_issued_at,
    )
    cleaned_rows = build_cleaned_seoul_weather_forecast_rows(raw_rows)
    load_result = load_seoul_weather_forecast_rows(
        database_url=settings.database_url,
        raw_rows=raw_rows,
        cleaned_rows=cleaned_rows,
        forecast_issued_at=forecast_issued_at,
        grid_x=settings.kma_forecast_grid_x,
        grid_y=settings.kma_forecast_grid_y,
    )

    return SeoulWeatherForecastRunResult(
        forecast_issued_at=forecast_issued_at,
        collected_rows=len(source_rows),
        raw_inserted_rows=load_result.raw_inserted_rows,
        staging_inserted_rows=load_result.staging_inserted_rows,
        mart_rows=load_result.mart_rows,
    )


def latest_available_forecast_issue_at(
    release_delay_minutes: int,
    now: datetime | None = None,
) -> datetime:
    current_time = now or datetime.now(SEOUL_TIMEZONE)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=SEOUL_TIMEZONE)
    else:
        current_time = current_time.astimezone(SEOUL_TIMEZONE)

    reference_time = current_time - timedelta(minutes=release_delay_minutes)
    for issue_hour in reversed(FORECAST_ISSUE_HOURS):
        if reference_time.hour >= issue_hour:
            return reference_time.replace(
                hour=issue_hour,
                minute=0,
                second=0,
                microsecond=0,
                tzinfo=None,
            )

    previous_date = reference_time.date() - timedelta(days=1)
    return datetime.combine(previous_date, datetime.min.time()).replace(hour=23)


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _parse_arguments(argv)
    settings = get_settings()
    issue_times = _resolve_issue_times(
        arguments,
        settings.forecast_release_delay_minutes,
    )

    for forecast_issued_at in issue_times:
        result = run_seoul_weather_forecast_pipeline(forecast_issued_at, settings)
        _print_result(result)


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load KMA Seoul hourly short-range weather forecast snapshots."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--issued-at",
        type=_parse_issue_datetime,
        help="Single KST issue time: YYYY-MM-DDTHH:00",
    )
    group.add_argument(
        "--date",
        type=date.fromisoformat,
        help="Load all eight official issue times on YYYY-MM-DD.",
    )
    group.add_argument(
        "--start-date",
        type=date.fromisoformat,
        help="First issue date for official historical backfill.",
    )
    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        help="Last issue date for official historical backfill.",
    )
    arguments = parser.parse_args(argv)

    if arguments.end_date and not arguments.start_date:
        parser.error("--end-date requires --start-date.")
    if arguments.start_date and not arguments.end_date:
        parser.error("--start-date requires --end-date.")
    if arguments.start_date and arguments.end_date < arguments.start_date:
        parser.error("--end-date must not be earlier than --start-date.")

    return arguments


def _resolve_issue_times(
    arguments: argparse.Namespace,
    release_delay_minutes: int,
) -> list[datetime]:
    if arguments.issued_at:
        return [arguments.issued_at]
    if arguments.date:
        return list(_issue_times_for_date(arguments.date))
    if arguments.start_date and arguments.end_date:
        return list(_issue_times_for_range(arguments.start_date, arguments.end_date))
    return [latest_available_forecast_issue_at(release_delay_minutes)]


def _issue_times_for_range(start_date: date, end_date: date) -> Iterator[datetime]:
    current_date = start_date
    while current_date <= end_date:
        yield from _issue_times_for_date(current_date)
        current_date += timedelta(days=1)


def _issue_times_for_date(target_date: date) -> Iterator[datetime]:
    for issue_hour in FORECAST_ISSUE_HOURS:
        yield datetime.combine(target_date, datetime.min.time()).replace(hour=issue_hour)


def _parse_issue_datetime(value: str) -> datetime:
    try:
        parsed_value = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "Use YYYY-MM-DDTHH:00 format."
        ) from exc

    if (
        parsed_value.hour not in FORECAST_ISSUE_HOURS
        or parsed_value.minute != 0
        or parsed_value.second != 0
        or parsed_value.microsecond != 0
    ):
        raise argparse.ArgumentTypeError(
            "Issue hour must be one of 02, 05, 08, 11, 14, 17, 20, or 23 KST."
        )
    return parsed_value.replace(tzinfo=None)


def _print_result(result: SeoulWeatherForecastRunResult) -> None:
    print(f"Forecast issued at: {result.forecast_issued_at.isoformat(sep=' ')}")
    print(f"Collected category rows: {result.collected_rows}")
    print(f"Raw inserted rows: {result.raw_inserted_rows}")
    print(f"Staging inserted or updated rows: {result.staging_inserted_rows}")
    print(f"Mart forecast hours: {result.mart_rows}")


if __name__ == "__main__":
    main()
