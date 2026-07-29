from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from itertools import islice
from typing import Any

from psycopg2.extras import execute_values
from sqlalchemy import create_engine, text


BULK_INSERT_PAGE_SIZE = 5_000
RAW_COLUMNS = (
    "source_file_date",
    "source_file_name",
    "source_row_number",
    "source_date_raw",
    "aggregation_basis_raw",
    "time_slot_raw",
    "origin_station_id",
    "origin_station_name",
    "destination_station_id",
    "destination_station_name",
    "passenger_count_raw",
    "total_usage_minutes_raw",
    "total_usage_distance_raw",
)
STAGING_COLUMNS = (
    "source_file_date",
    "source_file_name",
    "source_row_number",
    "source_date",
    "demand_at",
    "aggregation_type",
    "origin_station_id",
    "origin_station_name",
    "destination_station_id",
    "destination_station_name",
    "passenger_count",
    "is_valid",
    "validation_message",
)

INSERT_RAW_TRIP_OD_SQL = """
    INSERT INTO raw.bike_trip_od_5min (
        source_file_date,
        source_file_name,
        source_row_number,
        source_date_raw,
        aggregation_basis_raw,
        time_slot_raw,
        origin_station_id,
        origin_station_name,
        destination_station_id,
        destination_station_name,
        passenger_count_raw,
        total_usage_minutes_raw,
        total_usage_distance_raw
    )
    VALUES %s
    ON CONFLICT (source_file_date, source_file_name, source_row_number)
    DO NOTHING
    RETURNING id
"""

INSERT_STAGING_TRIP_OD_SQL = """
    INSERT INTO staging.bike_trip_od_cleaned (
        raw_id,
        source_date,
        demand_at,
        aggregation_type,
        origin_station_id,
        origin_station_name,
        destination_station_id,
        destination_station_name,
        passenger_count,
        is_valid,
        validation_message
    )
    SELECT
        raw_trip.id,
        input.source_date,
        input.demand_at,
        input.aggregation_type,
        input.origin_station_id,
        input.origin_station_name,
        input.destination_station_id,
        input.destination_station_name,
        input.passenger_count,
        input.is_valid,
        input.validation_message
    FROM (
        VALUES %s
    ) AS input (
        source_file_date,
        source_file_name,
        source_row_number,
        source_date,
        demand_at,
        aggregation_type,
        origin_station_id,
        origin_station_name,
        destination_station_id,
        destination_station_name,
        passenger_count,
        is_valid,
        validation_message
    )
    JOIN raw.bike_trip_od_5min AS raw_trip
        ON raw_trip.source_file_date = input.source_file_date
       AND raw_trip.source_file_name = input.source_file_name
       AND raw_trip.source_row_number = input.source_row_number
    ON CONFLICT (raw_id) DO NOTHING
    RETURNING id
"""

DELETE_MART_DEMAND_SQL = text(
    """
    DELETE FROM mart.station_demand_5min
    WHERE demand_at >= CAST(:source_file_date AS DATE)
      AND demand_at < CAST(:source_file_date AS DATE) + INTERVAL '1 day'
    """
)

UPSERT_MART_DEMAND_SQL = text(
    """
    WITH rental_counts AS (
        SELECT
            staged_trip.demand_at,
            staged_trip.origin_station_id AS station_id,
            MAX(staged_trip.origin_station_name) AS station_name,
            SUM(staged_trip.passenger_count)::INTEGER AS rental_count
        FROM staging.bike_trip_od_cleaned AS staged_trip
        JOIN raw.bike_trip_od_5min AS raw_trip
            ON raw_trip.id = staged_trip.raw_id
        WHERE raw_trip.source_file_date = :source_file_date
          AND staged_trip.is_valid = TRUE
          AND staged_trip.aggregation_type = 'departure'
        GROUP BY staged_trip.demand_at, staged_trip.origin_station_id
    ),
    return_counts AS (
        SELECT
            staged_trip.demand_at,
            staged_trip.destination_station_id AS station_id,
            MAX(staged_trip.destination_station_name) AS station_name,
            SUM(staged_trip.passenger_count)::INTEGER AS return_count
        FROM staging.bike_trip_od_cleaned AS staged_trip
        JOIN raw.bike_trip_od_5min AS raw_trip
            ON raw_trip.id = staged_trip.raw_id
        WHERE raw_trip.source_file_date = :source_file_date
          AND staged_trip.is_valid = TRUE
          AND staged_trip.aggregation_type = 'arrival'
        GROUP BY staged_trip.demand_at, staged_trip.destination_station_id
    )
    INSERT INTO mart.station_demand_5min (
        station_id,
        station_name,
        demand_at,
        rental_count,
        return_count,
        net_bike_change,
        updated_at
    )
    SELECT
        COALESCE(rental_counts.station_id, return_counts.station_id),
        COALESCE(rental_counts.station_name, return_counts.station_name),
        COALESCE(rental_counts.demand_at, return_counts.demand_at),
        COALESCE(rental_counts.rental_count, 0),
        COALESCE(return_counts.return_count, 0),
        COALESCE(return_counts.return_count, 0)
            - COALESCE(rental_counts.rental_count, 0),
        CURRENT_TIMESTAMP
    FROM rental_counts
    FULL OUTER JOIN return_counts
        ON rental_counts.demand_at = return_counts.demand_at
       AND rental_counts.station_id = return_counts.station_id
    ON CONFLICT (station_id, demand_at) DO UPDATE SET
        station_name = EXCLUDED.station_name,
        rental_count = EXCLUDED.rental_count,
        return_count = EXCLUDED.return_count,
        net_bike_change = EXCLUDED.net_bike_change,
        updated_at = CURRENT_TIMESTAMP
    """
)

COUNT_MART_DEMAND_SQL = text(
    """
    SELECT COUNT(*)
    FROM mart.station_demand_5min
    WHERE demand_at >= CAST(:source_file_date AS DATE)
      AND demand_at < CAST(:source_file_date AS DATE) + INTERVAL '1 day'
    """
)


def insert_raw_bike_trip_od_rows(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    return _insert_rows(
        database_url=database_url,
        rows=rows,
        column_names=RAW_COLUMNS,
        statement=INSERT_RAW_TRIP_OD_SQL,
        table_name="raw",
    )


def insert_cleaned_bike_trip_od_rows(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    return _insert_rows(
        database_url=database_url,
        rows=rows,
        column_names=STAGING_COLUMNS,
        statement=INSERT_STAGING_TRIP_OD_SQL,
        table_name="staging",
    )


def refresh_station_demand_5min(
    database_url: str,
    source_file_date: date,
) -> int:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            connection.execute(
                DELETE_MART_DEMAND_SQL,
                {"source_file_date": source_file_date},
            )
            connection.execute(
                UPSERT_MART_DEMAND_SQL,
                {"source_file_date": source_file_date},
            )
            mart_count = connection.execute(
                COUNT_MART_DEMAND_SQL,
                {"source_file_date": source_file_date},
            ).scalar_one()
    except Exception as exc:
        raise RuntimeError(f"Failed to refresh bike trip OD mart rows. {exc}") from exc

    return int(mart_count)


def _insert_rows(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
    column_names: tuple[str, ...],
    statement: str,
    table_name: str,
) -> int:
    if not rows:
        return 0

    engine = create_engine(database_url, pool_pre_ping=True)
    inserted_count = 0

    try:
        with engine.begin() as connection:
            cursor = connection.connection.cursor()
            try:
                for chunk in _chunked(rows, BULK_INSERT_PAGE_SIZE):
                    values = [
                        tuple(row.get(column_name) for column_name in column_names)
                        for row in chunk
                    ]
                    execute_values(cursor, statement, values, page_size=len(values))
                    inserted_count += len(cursor.fetchall())
            finally:
                cursor.close()
    except Exception as exc:
        raise RuntimeError(
            f"Failed to insert bike trip OD {table_name} rows. {exc}"
        ) from exc

    return inserted_count


def _chunked(
    rows: Sequence[Mapping[str, Any]],
    size: int,
) -> Iterator[Sequence[Mapping[str, Any]]]:
    row_iterator = iter(rows)
    while chunk := list(islice(row_iterator, size)):
        yield chunk
