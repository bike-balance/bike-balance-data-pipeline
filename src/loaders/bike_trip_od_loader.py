from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


INSERT_RAW_TRIP_OD_SQL = text(
    """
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
    VALUES (
        :source_file_date,
        :source_file_name,
        :source_row_number,
        :source_date_raw,
        :aggregation_basis_raw,
        :time_slot_raw,
        :origin_station_id,
        :origin_station_name,
        :destination_station_id,
        :destination_station_name,
        :passenger_count_raw,
        :total_usage_minutes_raw,
        :total_usage_distance_raw
    )
    ON CONFLICT (source_file_date, source_file_name, source_row_number)
    DO NOTHING
    """
)

INSERT_STAGING_TRIP_OD_SQL = text(
    """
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
        :source_date,
        :demand_at,
        :aggregation_type,
        :origin_station_id,
        :origin_station_name,
        :destination_station_id,
        :destination_station_name,
        :passenger_count,
        :is_valid,
        :validation_message
    FROM raw.bike_trip_od_5min AS raw_trip
    WHERE raw_trip.source_file_date = :source_file_date
      AND raw_trip.source_file_name = :source_file_name
      AND raw_trip.source_row_number = :source_row_number
    ON CONFLICT (raw_id) DO NOTHING
    """
)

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
    if not rows:
        return 0

    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(INSERT_RAW_TRIP_OD_SQL, list(rows))
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to insert bike trip OD raw rows. {exc}") from exc

    return result.rowcount if result.rowcount is not None and result.rowcount >= 0 else 0


def insert_cleaned_bike_trip_od_rows(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    if not rows:
        return 0

    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(INSERT_STAGING_TRIP_OD_SQL, list(rows))
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to insert bike trip OD staging rows. {exc}") from exc

    return result.rowcount if result.rowcount is not None and result.rowcount >= 0 else 0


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
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to refresh bike trip OD mart rows. {exc}") from exc

    return int(mart_count)
