from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from psycopg2.extras import execute_values
from sqlalchemy import create_engine, text


RAW_COLUMNS = (
    "source_date",
    "source_row_number",
    "source_observation_key",
    "weather_at_raw",
    "weather_station_id_raw",
    "weather_station_name_raw",
    "temperature_c_raw",
    "precipitation_mm_raw",
    "humidity_pct_raw",
    "wind_speed_mps_raw",
    "snowfall_cm_raw",
    "weather_condition_raw",
)
STAGING_COLUMNS = (
    "source_observation_key",
    "weather_at",
    "weather_station_id",
    "weather_station_name",
    "temperature_c",
    "precipitation_mm",
    "humidity_pct",
    "wind_speed_mps",
    "snowfall_cm",
    "weather_condition",
    "is_valid",
    "validation_message",
)

INSERT_RAW_SQL = """
    INSERT INTO raw.seoul_weather_hourly (
        source_date,
        source_row_number,
        source_observation_key,
        weather_at_raw,
        weather_station_id_raw,
        weather_station_name_raw,
        temperature_c_raw,
        precipitation_mm_raw,
        humidity_pct_raw,
        wind_speed_mps_raw,
        snowfall_cm_raw,
        weather_condition_raw
    )
    VALUES %s
    ON CONFLICT (source_observation_key) DO NOTHING
    RETURNING id
"""

INSERT_STAGING_SQL = """
    INSERT INTO staging.seoul_weather_hourly_cleaned (
        raw_id,
        weather_at,
        weather_station_id,
        weather_station_name,
        temperature_c,
        precipitation_mm,
        humidity_pct,
        wind_speed_mps,
        snowfall_cm,
        weather_condition,
        is_valid,
        validation_message
    )
    SELECT
        raw_weather.id,
        CAST(input.weather_at AS TIMESTAMP),
        input.weather_station_id,
        input.weather_station_name,
        CAST(input.temperature_c AS DOUBLE PRECISION),
        CAST(input.precipitation_mm AS DOUBLE PRECISION),
        CAST(input.humidity_pct AS DOUBLE PRECISION),
        CAST(input.wind_speed_mps AS DOUBLE PRECISION),
        CAST(input.snowfall_cm AS DOUBLE PRECISION),
        input.weather_condition,
        CAST(input.is_valid AS BOOLEAN),
        input.validation_message
    FROM (
        VALUES %s
    ) AS input (
        source_observation_key,
        weather_at,
        weather_station_id,
        weather_station_name,
        temperature_c,
        precipitation_mm,
        humidity_pct,
        wind_speed_mps,
        snowfall_cm,
        weather_condition,
        is_valid,
        validation_message
    )
    JOIN raw.seoul_weather_hourly AS raw_weather
        ON raw_weather.source_observation_key = input.source_observation_key
    ON CONFLICT (raw_id) DO NOTHING
    RETURNING id
"""

DELETE_MART_SQL = text(
    """
    DELETE FROM mart.seoul_weather_hourly
    WHERE weather_station_id = :weather_station_id
      AND weather_at >= CAST(:source_date AS DATE)
      AND weather_at < CAST(:source_date AS DATE) + INTERVAL '1 day'
    """
)

UPSERT_MART_SQL = text(
    """
    INSERT INTO mart.seoul_weather_hourly (
        weather_at,
        weather_station_id,
        temperature_c,
        precipitation_mm,
        humidity_pct,
        wind_speed_mps,
        snowfall_cm,
        weather_condition,
        updated_at
    )
    SELECT
        staged_weather.weather_at,
        staged_weather.weather_station_id,
        staged_weather.temperature_c,
        staged_weather.precipitation_mm,
        staged_weather.humidity_pct,
        staged_weather.wind_speed_mps,
        staged_weather.snowfall_cm,
        staged_weather.weather_condition,
        CURRENT_TIMESTAMP
    FROM staging.seoul_weather_hourly_cleaned AS staged_weather
    JOIN raw.seoul_weather_hourly AS raw_weather
        ON raw_weather.id = staged_weather.raw_id
    WHERE raw_weather.source_date = :source_date
      AND staged_weather.weather_station_id = :weather_station_id
      AND staged_weather.is_valid = TRUE
    ON CONFLICT (weather_station_id, weather_at) DO UPDATE SET
        temperature_c = EXCLUDED.temperature_c,
        precipitation_mm = EXCLUDED.precipitation_mm,
        humidity_pct = EXCLUDED.humidity_pct,
        wind_speed_mps = EXCLUDED.wind_speed_mps,
        snowfall_cm = EXCLUDED.snowfall_cm,
        weather_condition = EXCLUDED.weather_condition,
        updated_at = CURRENT_TIMESTAMP
    """
)

COUNT_MART_SQL = text(
    """
    SELECT COUNT(*)
    FROM mart.seoul_weather_hourly
    WHERE weather_station_id = :weather_station_id
      AND weather_at >= CAST(:source_date AS DATE)
      AND weather_at < CAST(:source_date AS DATE) + INTERVAL '1 day'
    """
)


@dataclass(frozen=True)
class SeoulWeatherLoadResult:
    raw_inserted_rows: int
    staging_inserted_rows: int
    mart_rows: int


def load_seoul_weather_rows(
    database_url: str,
    raw_rows: Sequence[Mapping[str, Any]],
    cleaned_rows: Sequence[Mapping[str, Any]],
    source_date: date,
    weather_station_id: str,
) -> SeoulWeatherLoadResult:
    if not raw_rows:
        return SeoulWeatherLoadResult(0, 0, 0)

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
                "source_date": source_date,
                "weather_station_id": weather_station_id,
            }
            connection.execute(DELETE_MART_SQL, parameters)
            connection.execute(UPSERT_MART_SQL, parameters)
            mart_rows = int(
                connection.execute(COUNT_MART_SQL, parameters).scalar_one()
            )
    except Exception as exc:
        raise RuntimeError(f"Failed to load Seoul hourly weather rows. {exc}") from exc
    finally:
        engine.dispose()

    return SeoulWeatherLoadResult(
        raw_inserted_rows=raw_inserted_rows,
        staging_inserted_rows=staging_inserted_rows,
        mart_rows=mart_rows,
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
