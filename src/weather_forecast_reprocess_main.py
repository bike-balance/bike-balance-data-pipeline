from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from datetime import datetime
from typing import Any

from src.config.settings import get_settings
from src.loaders.seoul_weather_forecast_loader import (
    iter_seoul_weather_forecast_raw_batches,
    rebuild_seoul_weather_forecast_mart_range,
    upsert_seoul_weather_forecast_cleaned_batches,
)
from src.transforms.seoul_weather_forecast_transformer import (
    build_cleaned_seoul_weather_forecast_rows,
)


DEFAULT_BATCH_SIZE = 5_000


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Reprocess stored forecast raw rows into staging and mart."
    )
    parser.add_argument("--start-issued-at", type=datetime.fromisoformat, required=True)
    parser.add_argument("--end-issued-at", type=datetime.fromisoformat, required=True)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    arguments = parser.parse_args(argv)
    if arguments.end_issued_at < arguments.start_issued_at:
        parser.error("--end-issued-at must not be earlier than --start-issued-at.")
    if arguments.batch_size <= 0:
        parser.error("--batch-size must be positive.")

    settings = get_settings()
    processed_raw_rows = 0

    def build_cleaned_batches() -> Iterator[list[dict[str, Any]]]:
        nonlocal processed_raw_rows
        raw_batches = iter_seoul_weather_forecast_raw_batches(
            database_url=settings.database_url,
            forecast_issued_at_start=arguments.start_issued_at,
            forecast_issued_at_end=arguments.end_issued_at,
            batch_size=arguments.batch_size,
        )
        for raw_rows in raw_batches:
            processed_raw_rows += len(raw_rows)
            yield build_cleaned_seoul_weather_forecast_rows(raw_rows)

    changed_staging_rows = upsert_seoul_weather_forecast_cleaned_batches(
        settings.database_url,
        build_cleaned_batches(),
    )
    mart_rows = rebuild_seoul_weather_forecast_mart_range(
        database_url=settings.database_url,
        forecast_issued_at_start=arguments.start_issued_at,
        forecast_issued_at_end=arguments.end_issued_at,
        grid_x=settings.kma_forecast_grid_x,
        grid_y=settings.kma_forecast_grid_y,
    )

    print(f"Processed raw rows: {processed_raw_rows}")
    print(f"Staging inserted or updated rows: {changed_staging_rows}")
    print(f"Mart forecast hours: {mart_rows}")


if __name__ == "__main__":
    main()
