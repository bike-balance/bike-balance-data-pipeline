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
        raise RuntimeError(f"PostgreSQL 적재 중 오류가 발생했습니다. {exc}") from exc

    return result.rowcount if result.rowcount is not None else len(rows)
