from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


UPSERT_DEMAND_FORECAST_SQL = text(
    """
    INSERT INTO prediction.station_demand_forecast (
        station_id,
        station_name,
        forecast_target_at,
        prediction_horizon_minutes,
        predicted_parking_bike_count,
        predicted_rack_rate,
        model_name,
        model_version,
        source_collected_at
    )
    VALUES (
        :station_id,
        :station_name,
        :forecast_target_at,
        :prediction_horizon_minutes,
        :predicted_parking_bike_count,
        :predicted_rack_rate,
        :model_name,
        :model_version,
        :source_collected_at
    )
    ON CONFLICT (station_id, forecast_target_at, model_name, model_version)
    DO UPDATE SET
        station_name = EXCLUDED.station_name,
        prediction_horizon_minutes = EXCLUDED.prediction_horizon_minutes,
        predicted_parking_bike_count = EXCLUDED.predicted_parking_bike_count,
        predicted_rack_rate = EXCLUDED.predicted_rack_rate,
        source_collected_at = EXCLUDED.source_collected_at,
        forecast_created_at = CURRENT_TIMESTAMP
    """
)

UPSERT_REBALANCE_RECOMMENDATION_SQL = text(
    """
    INSERT INTO prediction.station_rebalance_recommendation (
        forecast_id,
        station_id,
        station_name,
        recommendation_type,
        recommended_bike_count,
        reason,
        forecast_target_at
    )
    VALUES (
        :forecast_id,
        :station_id,
        :station_name,
        :recommendation_type,
        :recommended_bike_count,
        :reason,
        :forecast_target_at
    )
    ON CONFLICT (forecast_id)
    DO UPDATE SET
        station_id = EXCLUDED.station_id,
        station_name = EXCLUDED.station_name,
        recommendation_type = EXCLUDED.recommendation_type,
        recommended_bike_count = EXCLUDED.recommended_bike_count,
        reason = EXCLUDED.reason,
        forecast_target_at = EXCLUDED.forecast_target_at,
        recommendation_created_at = CURRENT_TIMESTAMP
    """
)


def upsert_station_demand_forecasts(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    if not rows:
        return 0

    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(UPSERT_DEMAND_FORECAST_SQL, list(rows))
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to upsert PostgreSQL demand forecasts. {exc}") from exc

    return result.rowcount if result.rowcount is not None else len(rows)


def upsert_station_rebalance_recommendations(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    if not rows:
        return 0

    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(UPSERT_REBALANCE_RECOMMENDATION_SQL, list(rows))
    except SQLAlchemyError as exc:
        raise RuntimeError(
            f"Failed to upsert PostgreSQL rebalance recommendations. {exc}"
        ) from exc

    return result.rowcount if result.rowcount is not None else len(rows)


def insert_station_rebalance_recommendations(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    return upsert_station_rebalance_recommendations(database_url, rows)
