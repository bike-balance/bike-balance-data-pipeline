from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.collectors.seoul_weather_forecast_file_collector import (
    SeoulWeatherForecastFileEntry,
    inspect_seoul_weather_forecast_zip,
    iter_seoul_weather_forecast_file_rows,
    validate_required_forecast_categories,
)
from src.config.settings import Settings, get_settings
from src.loaders.seoul_weather_forecast_loader import (
    load_seoul_weather_forecast_backfill_batches,
)
from src.transforms.seoul_weather_forecast_transformer import (
    build_cleaned_seoul_weather_forecast_row,
    transform_seoul_weather_forecast_row,
)


DEFAULT_BATCH_SIZE = 5_000


@dataclass(frozen=True)
class SeoulWeatherForecastBackfillRunResult:
    source_files: int
    parsed_rows: int
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int
    first_forecast_issued_at: datetime
    last_forecast_issued_at: datetime


def run_seoul_weather_forecast_backfill(
    zip_paths: Sequence[str | Path],
    settings: Settings,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> SeoulWeatherForecastBackfillRunResult:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    entries = _inspect_zip_files(zip_paths, settings)
    parsed_row_count = 0

    def build_batches() -> Iterator[
        tuple[list[dict[str, Any]], list[dict[str, Any]]]
    ]:
        nonlocal parsed_row_count
        raw_batch: list[dict[str, Any]] = []
        cleaned_batch: list[dict[str, Any]] = []

        for file_row in iter_seoul_weather_forecast_file_rows(entries):
            parsed_row_count += 1
            raw_row = transform_seoul_weather_forecast_row(
                file_row.source_row,
                file_row.forecast_issued_at,
                parsed_row_count,
            )
            raw_batch.append(raw_row)
            cleaned_batch.append(build_cleaned_seoul_weather_forecast_row(raw_row))

            if len(raw_batch) >= batch_size:
                yield raw_batch, cleaned_batch
                raw_batch = []
                cleaned_batch = []

        if raw_batch:
            yield raw_batch, cleaned_batch

    load_result = load_seoul_weather_forecast_backfill_batches(
        database_url=settings.database_url,
        batches=build_batches(),
        grid_x=settings.kma_forecast_grid_x,
        grid_y=settings.kma_forecast_grid_y,
    )
    return SeoulWeatherForecastBackfillRunResult(
        source_files=len(entries),
        parsed_rows=parsed_row_count,
        raw_inserted_rows=load_result.raw_inserted_rows,
        staging_inserted_rows=load_result.staging_inserted_rows,
        mart_rows=load_result.mart_rows,
        first_forecast_issued_at=load_result.first_forecast_issued_at,
        last_forecast_issued_at=load_result.last_forecast_issued_at,
    )


def _inspect_zip_files(
    zip_paths: Sequence[str | Path],
    settings: Settings,
) -> list[SeoulWeatherForecastFileEntry]:
    if not zip_paths:
        raise ValueError("At least one KMA forecast ZIP path is required.")

    all_entries: list[SeoulWeatherForecastFileEntry] = []
    for zip_path in zip_paths:
        entries = inspect_seoul_weather_forecast_zip(
            zip_path,
            expected_grid_x=settings.kma_forecast_grid_x,
            expected_grid_y=settings.kma_forecast_grid_y,
        )
        validate_required_forecast_categories(entries)
        all_entries.extend(entries)
    return all_entries


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Load official KMA short-range forecast fileset ZIP files."
    )
    parser.add_argument(
        "--source-zip",
        type=Path,
        nargs="+",
        required=True,
        help="One or more monthly KMA forecast fileset ZIP paths.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Rows per database batch. Default: {DEFAULT_BATCH_SIZE}",
    )
    arguments = parser.parse_args(argv)
    result = run_seoul_weather_forecast_backfill(
        arguments.source_zip,
        get_settings(),
        arguments.batch_size,
    )

    print(f"Source CSV files: {result.source_files}")
    print(f"Parsed category rows: {result.parsed_rows}")
    print(f"Raw inserted rows: {result.raw_inserted_rows}")
    print(f"Staging inserted or updated rows: {result.staging_inserted_rows}")
    print(f"Mart forecast hours: {result.mart_rows}")
    print(
        "Forecast issue range: "
        f"{result.first_forecast_issued_at.isoformat(sep=' ')} ~ "
        f"{result.last_forecast_issued_at.isoformat(sep=' ')}"
    )


if __name__ == "__main__":
    main()
