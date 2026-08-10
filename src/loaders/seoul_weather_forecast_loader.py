from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg2.extras import execute_values
from sqlalchemy import create_engine, text


RAW_COLUMNS = (
    "requested_forecast_issued_at",
    "source_row_number",
    "source_forecast_key",
    "base_date_raw",
    "base_time_raw",
    "forecast_date_raw",
    "forecast_time_raw",
    "grid_x_raw",
    "grid_y_raw",
    "category_raw",
    "forecast_value_raw",
)
STAGING_COLUMNS = (
    "source_forecast_key",
    "forecast_value_raw",
    "forecast_issued_at",
    "forecast_at",
    "grid_x",
    "grid_y",
    "category",
    "numeric_value",
    "normalized_value_text",
    "is_valid",
    "validation_message",
)

INSERT_RAW_SQL = """
    INSERT INTO raw.seoul_weather_forecast_snapshot (
        requested_forecast_issued_at,
        source_row_number,
        source_forecast_key,
        base_date_raw,
        base_time_raw,
        forecast_date_raw,
        forecast_time_raw,
        grid_x_raw,
        grid_y_raw,
        category_raw,
        forecast_value_raw
    )
    VALUES %s
    ON CONFLICT (source_forecast_key) DO NOTHING
    RETURNING id
"""

INSERT_STAGING_SQL = """
    INSERT INTO staging.seoul_weather_forecast_cleaned AS existing (
        raw_id,
        forecast_issued_at,
        forecast_at,
        grid_x,
        grid_y,
        category,
        numeric_value,
        normalized_value_text,
        is_valid,
        validation_message
    )
    SELECT
        raw_forecast.id,
        CAST(input.forecast_issued_at AS TIMESTAMP),
        CAST(input.forecast_at AS TIMESTAMP),
        CAST(input.grid_x AS INTEGER),
        CAST(input.grid_y AS INTEGER),
        input.category,
        CAST(input.numeric_value AS DOUBLE PRECISION),
        input.normalized_value_text,
        CAST(input.is_valid AS BOOLEAN),
        input.validation_message
    FROM (
        VALUES %s
    ) AS input (
        source_forecast_key,
        forecast_value_raw,
        forecast_issued_at,
        forecast_at,
        grid_x,
        grid_y,
        category,
        numeric_value,
        normalized_value_text,
        is_valid,
        validation_message
    )
    JOIN raw.seoul_weather_forecast_snapshot AS raw_forecast
        ON raw_forecast.source_forecast_key = input.source_forecast_key
       AND raw_forecast.forecast_value_raw IS NOT DISTINCT FROM
           input.forecast_value_raw
    ON CONFLICT (raw_id) DO UPDATE SET
        forecast_issued_at = EXCLUDED.forecast_issued_at,
        forecast_at = EXCLUDED.forecast_at,
        grid_x = EXCLUDED.grid_x,
        grid_y = EXCLUDED.grid_y,
        category = EXCLUDED.category,
        numeric_value = EXCLUDED.numeric_value,
        normalized_value_text = EXCLUDED.normalized_value_text,
        is_valid = EXCLUDED.is_valid,
        validation_message = EXCLUDED.validation_message
    WHERE (
        existing.forecast_issued_at,
        existing.forecast_at,
        existing.grid_x,
        existing.grid_y,
        existing.category,
        existing.numeric_value,
        existing.normalized_value_text,
        existing.is_valid,
        existing.validation_message
    ) IS DISTINCT FROM (
        EXCLUDED.forecast_issued_at,
        EXCLUDED.forecast_at,
        EXCLUDED.grid_x,
        EXCLUDED.grid_y,
        EXCLUDED.category,
        EXCLUDED.numeric_value,
        EXCLUDED.normalized_value_text,
        EXCLUDED.is_valid,
        EXCLUDED.validation_message
    )
    RETURNING id
"""

UPSERT_MART_SQL = text(
    """
    INSERT INTO mart.seoul_weather_forecast_hourly (
        forecast_issued_at,
        forecast_at,
        grid_x,
        grid_y,
        temperature_c,
        precipitation_mm,
        precipitation_value_raw,
        precipitation_probability_pct,
        humidity_pct,
        wind_speed_mps,
        wind_speed_value_raw,
        snowfall_cm,
        snowfall_value_raw,
        sky_condition_code,
        precipitation_type_code,
        source_category_count,
        updated_at
    )
    SELECT
        staged.forecast_issued_at,
        staged.forecast_at,
        staged.grid_x,
        staged.grid_y,
        MAX(staged.numeric_value) FILTER (WHERE staged.category = 'TMP'),
        MAX(staged.numeric_value) FILTER (WHERE staged.category = 'PCP'),
        MAX(staged.normalized_value_text) FILTER (WHERE staged.category = 'PCP'),
        MAX(staged.numeric_value) FILTER (WHERE staged.category = 'POP'),
        MAX(staged.numeric_value) FILTER (WHERE staged.category = 'REH'),
        MAX(staged.numeric_value) FILTER (WHERE staged.category = 'WSD'),
        MAX(staged.normalized_value_text) FILTER (WHERE staged.category = 'WSD'),
        MAX(staged.numeric_value) FILTER (WHERE staged.category = 'SNO'),
        MAX(staged.normalized_value_text) FILTER (WHERE staged.category = 'SNO'),
        MAX(staged.normalized_value_text) FILTER (WHERE staged.category = 'SKY'),
        MAX(staged.normalized_value_text) FILTER (WHERE staged.category = 'PTY'),
        COUNT(*),
        CURRENT_TIMESTAMP
    FROM staging.seoul_weather_forecast_cleaned AS staged
    WHERE staged.forecast_issued_at >= :forecast_issued_at_start
      AND staged.forecast_issued_at <= :forecast_issued_at_end
      AND staged.grid_x = :grid_x
      AND staged.grid_y = :grid_y
      AND staged.is_valid = TRUE
    GROUP BY
        staged.forecast_issued_at,
        staged.forecast_at,
        staged.grid_x,
        staged.grid_y
    ON CONFLICT (grid_x, grid_y, forecast_issued_at, forecast_at)
    DO UPDATE SET
        temperature_c = EXCLUDED.temperature_c,
        precipitation_mm = EXCLUDED.precipitation_mm,
        precipitation_value_raw = EXCLUDED.precipitation_value_raw,
        precipitation_probability_pct = EXCLUDED.precipitation_probability_pct,
        humidity_pct = EXCLUDED.humidity_pct,
        wind_speed_mps = EXCLUDED.wind_speed_mps,
        wind_speed_value_raw = EXCLUDED.wind_speed_value_raw,
        snowfall_cm = EXCLUDED.snowfall_cm,
        snowfall_value_raw = EXCLUDED.snowfall_value_raw,
        sky_condition_code = EXCLUDED.sky_condition_code,
        precipitation_type_code = EXCLUDED.precipitation_type_code,
        source_category_count = EXCLUDED.source_category_count,
        updated_at = CURRENT_TIMESTAMP
    """
)

COUNT_MART_SQL = text(
    """
    SELECT COUNT(*)
    FROM mart.seoul_weather_forecast_hourly
    WHERE forecast_issued_at = :forecast_issued_at
      AND grid_x = :grid_x
      AND grid_y = :grid_y
    """
)

COUNT_MART_RANGE_SQL = text(
    """
    SELECT COUNT(*)
    FROM mart.seoul_weather_forecast_hourly
    WHERE forecast_issued_at >= :forecast_issued_at_start
      AND forecast_issued_at <= :forecast_issued_at_end
      AND grid_x = :grid_x
      AND grid_y = :grid_y
    """
)

SELECT_RAW_RANGE_SQL = text(
    """
    SELECT
        requested_forecast_issued_at,
        source_row_number,
        source_forecast_key,
        base_date_raw,
        base_time_raw,
        forecast_date_raw,
        forecast_time_raw,
        grid_x_raw,
        grid_y_raw,
        category_raw,
        forecast_value_raw
    FROM raw.seoul_weather_forecast_snapshot
    WHERE requested_forecast_issued_at >= :forecast_issued_at_start
      AND requested_forecast_issued_at <= :forecast_issued_at_end
    ORDER BY id
    """
)


@dataclass(frozen=True)
class SeoulWeatherForecastLoadResult:
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int


@dataclass(frozen=True)
class SeoulWeatherForecastBackfillLoadResult:
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int
    first_forecast_issued_at: datetime
    last_forecast_issued_at: datetime


def iter_seoul_weather_forecast_raw_batches(
    database_url: str,
    forecast_issued_at_start: datetime,
    forecast_issued_at_end: datetime,
    batch_size: int,
) -> Iterable[list[dict[str, Any]]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    engine = create_engine(database_url, pool_pre_ping=True)
    parameters = {
        "forecast_issued_at_start": forecast_issued_at_start,
        "forecast_issued_at_end": forecast_issued_at_end,
    }
    try:
        with engine.connect() as connection:
            result = connection.execution_options(stream_results=True).execute(
                SELECT_RAW_RANGE_SQL,
                parameters,
            )
            mappings = result.mappings()
            while rows := mappings.fetchmany(batch_size):
                yield [dict(row) for row in rows]
    except Exception as exc:
        raise RuntimeError(
            f"Failed to read Seoul weather forecast raw rows. {exc}"
        ) from exc
    finally:
        engine.dispose()


def upsert_seoul_weather_forecast_cleaned_batches(
    database_url: str,
    cleaned_batches: Iterable[Sequence[Mapping[str, Any]]],
) -> int:
    engine = create_engine(database_url, pool_pre_ping=True)
    changed_rows = 0
    try:
        for cleaned_rows in cleaned_batches:
            if not cleaned_rows:
                continue
            with engine.begin() as connection:
                changed_rows += _execute_values_insert(
                    connection.connection.cursor(),
                    INSERT_STAGING_SQL,
                    cleaned_rows,
                    STAGING_COLUMNS,
                )
    except Exception as exc:
        raise RuntimeError(
            f"Failed to reprocess Seoul weather forecast staging rows. {exc}"
        ) from exc
    finally:
        engine.dispose()
    return changed_rows


def rebuild_seoul_weather_forecast_mart_range(
    database_url: str,
    forecast_issued_at_start: datetime,
    forecast_issued_at_end: datetime,
    grid_x: int,
    grid_y: int,
) -> int:
    parameters = {
        "forecast_issued_at_start": forecast_issued_at_start,
        "forecast_issued_at_end": forecast_issued_at_end,
        "grid_x": grid_x,
        "grid_y": grid_y,
    }
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            connection.execute(UPSERT_MART_SQL, parameters)
            return int(
                connection.execute(COUNT_MART_RANGE_SQL, parameters).scalar_one()
            )
    except Exception as exc:
        raise RuntimeError(
            f"Failed to rebuild Seoul weather forecast mart rows. {exc}"
        ) from exc
    finally:
        engine.dispose()


def load_seoul_weather_forecast_rows(
    database_url: str,
    raw_rows: Sequence[Mapping[str, Any]],
    cleaned_rows: Sequence[Mapping[str, Any]],
    forecast_issued_at: datetime,
    grid_x: int,
    grid_y: int,
) -> SeoulWeatherForecastLoadResult:
    if not raw_rows:
        return SeoulWeatherForecastLoadResult(0, 0, 0)

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            raw_inserted_rows = _execute_values_insert(
                connection.connection.cursor(),
                INSERT_RAW_SQL,
                raw_rows,
                RAW_COLUMNS,
            )
            staging_inserted_rows = _execute_values_insert(
                connection.connection.cursor(),
                INSERT_STAGING_SQL,
                cleaned_rows,
                STAGING_COLUMNS,
            )
            parameters = {
                "forecast_issued_at": forecast_issued_at,
                "forecast_issued_at_start": forecast_issued_at,
                "forecast_issued_at_end": forecast_issued_at,
                "grid_x": grid_x,
                "grid_y": grid_y,
            }
            connection.execute(UPSERT_MART_SQL, parameters)
            mart_rows = int(
                connection.execute(COUNT_MART_SQL, parameters).scalar_one()
            )
    except Exception as exc:
        raise RuntimeError(
            f"Failed to load Seoul hourly weather forecast rows. {exc}"
        ) from exc
    finally:
        engine.dispose()

    return SeoulWeatherForecastLoadResult(
        raw_inserted_rows=raw_inserted_rows,
        staging_inserted_rows=staging_inserted_rows,
        mart_rows=mart_rows,
    )


def load_seoul_weather_forecast_backfill_batches(
    database_url: str,
    batches: Iterable[
        tuple[
            Sequence[Mapping[str, Any]],
            Sequence[Mapping[str, Any]],
        ]
    ],
    grid_x: int,
    grid_y: int,
) -> SeoulWeatherForecastBackfillLoadResult:
    engine = create_engine(database_url, pool_pre_ping=True)
    raw_inserted_rows = 0
    staging_inserted_rows = 0
    first_forecast_issued_at: datetime | None = None
    last_forecast_issued_at: datetime | None = None

    try:
        for raw_rows, cleaned_rows in batches:
            if not raw_rows:
                continue

            batch_issue_times = [
                row["requested_forecast_issued_at"] for row in raw_rows
            ]
            batch_first_issue = min(batch_issue_times)
            batch_last_issue = max(batch_issue_times)
            if (
                first_forecast_issued_at is None
                or batch_first_issue < first_forecast_issued_at
            ):
                first_forecast_issued_at = batch_first_issue
            if (
                last_forecast_issued_at is None
                or batch_last_issue > last_forecast_issued_at
            ):
                last_forecast_issued_at = batch_last_issue

            with engine.begin() as connection:
                raw_inserted_rows += _execute_values_insert(
                    connection.connection.cursor(),
                    INSERT_RAW_SQL,
                    raw_rows,
                    RAW_COLUMNS,
                )
                staging_inserted_rows += _execute_values_insert(
                    connection.connection.cursor(),
                    INSERT_STAGING_SQL,
                    cleaned_rows,
                    STAGING_COLUMNS,
                )

        if first_forecast_issued_at is None or last_forecast_issued_at is None:
            raise ValueError("Forecast backfill did not contain any source rows.")

        parameters = {
            "forecast_issued_at_start": first_forecast_issued_at,
            "forecast_issued_at_end": last_forecast_issued_at,
            "grid_x": grid_x,
            "grid_y": grid_y,
        }
        with engine.begin() as connection:
            connection.execute(UPSERT_MART_SQL, parameters)
            mart_rows = int(
                connection.execute(COUNT_MART_RANGE_SQL, parameters).scalar_one()
            )
    except Exception as exc:
        raise RuntimeError(
            f"Failed to load Seoul weather forecast backfill rows. {exc}"
        ) from exc
    finally:
        engine.dispose()

    return SeoulWeatherForecastBackfillLoadResult(
        raw_inserted_rows=raw_inserted_rows,
        staging_inserted_rows=staging_inserted_rows,
        mart_rows=mart_rows,
        first_forecast_issued_at=first_forecast_issued_at,
        last_forecast_issued_at=last_forecast_issued_at,
    )


def _execute_values_insert(
    cursor,
    statement: str,
    rows: Sequence[Mapping[str, Any]],
    column_names: tuple[str, ...],
) -> int:
    try:
        values = [
            tuple(row.get(column_name) for column_name in column_names)
            for row in rows
        ]
        execute_values(cursor, statement, values, page_size=len(values))
        return len(cursor.fetchall())
    finally:
        cursor.close()
