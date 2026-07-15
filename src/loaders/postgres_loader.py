from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


INSERT_BIKE_STATUS_SQL = text(
    """
    INSERT INTO raw.bike_station_status (
        collected_at,
        station_id,
        station_name,
        parking_bike_count,
        rack_count,
        rack_rate,
        latitude,
        longitude
    )
    VALUES (
        :collected_at,
        :station_id,
        :station_name,
        :parking_bike_count,
        :rack_count,
        :rack_rate,
        :latitude,
        :longitude
    )
    """
)

INSERT_STAGING_STATUS_SQL = text(
    """
    INSERT INTO staging.bike_station_status_cleaned (
        raw_id,
        collected_at,
        station_id,
        station_name,
        parking_bike_count,
        rack_count,
        rack_rate,
        latitude,
        longitude,
        is_valid,
        validation_message
    )
    SELECT
        raw_status.id,
        raw_status.collected_at,
        raw_status.station_id,
        raw_status.station_name,
        raw_status.parking_bike_count,
        raw_status.rack_count,
        raw_status.rack_rate,
        raw_status.latitude,
        raw_status.longitude,
        (
            (raw_status.parking_bike_count IS NULL OR raw_status.parking_bike_count >= 0)
            AND (raw_status.rack_count IS NULL OR raw_status.rack_count >= 0)
            AND (raw_status.rack_rate IS NULL OR raw_status.rack_rate >= 0)
            AND (raw_status.latitude IS NULL OR raw_status.latitude BETWEEN -90 AND 90)
            AND (raw_status.longitude IS NULL OR raw_status.longitude BETWEEN -180 AND 180)
        ) AS is_valid,
        NULLIF(
            CONCAT_WS(
                '; ',
                CASE WHEN raw_status.parking_bike_count < 0 THEN 'parking_bike_count is negative' END,
                CASE WHEN raw_status.rack_count < 0 THEN 'rack_count is negative' END,
                CASE WHEN raw_status.rack_rate < 0 THEN 'rack_rate is negative' END,
                CASE WHEN raw_status.latitude NOT BETWEEN -90 AND 90 THEN 'latitude is out of range' END,
                CASE WHEN raw_status.longitude NOT BETWEEN -180 AND 180 THEN 'longitude is out of range' END
            ),
            ''
        ) AS validation_message
    FROM raw.bike_station_status AS raw_status
    WHERE raw_status.collected_at = :collected_at
      AND raw_status.station_id IS NOT NULL
      AND raw_status.station_id <> ''
      AND NOT EXISTS (
          SELECT 1
          FROM staging.bike_station_status_cleaned AS staged_status
          WHERE staged_status.raw_id = raw_status.id
      )
    """
)

UPSERT_LATEST_STATUS_SQL = text(
    """
    INSERT INTO mart.latest_station_status (
        station_id,
        station_name,
        parking_bike_count,
        rack_count,
        rack_rate,
        latitude,
        longitude,
        collected_at,
        source_staging_id,
        updated_at
    )
    SELECT DISTINCT ON (staged_status.station_id)
        staged_status.station_id,
        staged_status.station_name,
        staged_status.parking_bike_count,
        staged_status.rack_count,
        staged_status.rack_rate,
        staged_status.latitude,
        staged_status.longitude,
        staged_status.collected_at,
        staged_status.id,
        CURRENT_TIMESTAMP
    FROM staging.bike_station_status_cleaned AS staged_status
    WHERE staged_status.collected_at = :collected_at
      AND staged_status.is_valid = TRUE
    ORDER BY staged_status.station_id, staged_status.collected_at DESC, staged_status.id DESC
    ON CONFLICT (station_id) DO UPDATE SET
        station_name = EXCLUDED.station_name,
        parking_bike_count = EXCLUDED.parking_bike_count,
        rack_count = EXCLUDED.rack_count,
        rack_rate = EXCLUDED.rack_rate,
        latitude = EXCLUDED.latitude,
        longitude = EXCLUDED.longitude,
        collected_at = EXCLUDED.collected_at,
        source_staging_id = EXCLUDED.source_staging_id,
        updated_at = CURRENT_TIMESTAMP
    WHERE mart.latest_station_status.collected_at <= EXCLUDED.collected_at
    """
)

DELETE_STALE_LATEST_STATUS_SQL = text(
    """
    DELETE FROM mart.latest_station_status AS mart_status
    WHERE NOT EXISTS (
        SELECT 1
        FROM staging.bike_station_status_cleaned AS staged_status
        WHERE staged_status.collected_at = :collected_at
          AND staged_status.is_valid = TRUE
          AND staged_status.station_id = mart_status.station_id
    )
    """
)

COUNT_LATEST_STATUS_SQL = text(
    """
    SELECT COUNT(*)
    FROM mart.latest_station_status
    """
)


def insert_bike_station_status(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    if not rows:
        return 0

    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(INSERT_BIKE_STATUS_SQL, list(rows))
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to insert rows into PostgreSQL raw table. {exc}") from exc

    return result.rowcount if result.rowcount is not None else len(rows)


def insert_staging_bike_station_status(
    database_url: str,
    collected_at: Any,
) -> int:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(
                INSERT_STAGING_STATUS_SQL,
                {"collected_at": collected_at},
            )
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to insert rows into PostgreSQL staging table. {exc}") from exc

    return result.rowcount if result.rowcount is not None else 0


def refresh_latest_station_status(
    database_url: str,
    collected_at: Any,
) -> int:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            connection.execute(
                UPSERT_LATEST_STATUS_SQL,
                {"collected_at": collected_at},
            )
            connection.execute(
                DELETE_STALE_LATEST_STATUS_SQL,
                {"collected_at": collected_at},
            )
            mart_count = connection.execute(COUNT_LATEST_STATUS_SQL).scalar_one()
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to refresh PostgreSQL mart table. {exc}") from exc

    return int(mart_count)
