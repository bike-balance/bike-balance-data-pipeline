from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.loaders.prediction_loader import upsert_station_demand_forecasts


MODEL_NAME = "current_value_baseline"
MODEL_VERSION = "v1"

SELECT_LATEST_STATION_STATUS_SQL = text(
    """
    SELECT
        station_id,
        station_name,
        parking_bike_count,
        rack_rate,
        collected_at
    FROM mart.latest_station_status
    WHERE collected_at = (
        SELECT MAX(collected_at)
        FROM mart.latest_station_status
    )
    ORDER BY station_id
    """
)


def build_current_value_forecasts(
    latest_status_rows: list[Mapping[str, Any]],
    horizon_minutes: int = 10,
) -> list[dict[str, Any]]:
    if horizon_minutes <= 0:
        raise ValueError("horizon_minutes must be greater than 0.")

    forecast_rows: list[dict[str, Any]] = []

    for row in latest_status_rows:
        source_collected_at = row["collected_at"]
        forecast_rows.append(
            {
                "station_id": row["station_id"],
                "station_name": row["station_name"],
                "forecast_target_at": source_collected_at
                + timedelta(minutes=horizon_minutes),
                "prediction_horizon_minutes": horizon_minutes,
                "predicted_parking_bike_count": row["parking_bike_count"],
                "predicted_rack_rate": row["rack_rate"],
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
                "source_collected_at": source_collected_at,
            }
        )

    return forecast_rows


def fetch_latest_station_status_rows(database_url: str) -> list[Mapping[str, Any]]:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(SELECT_LATEST_STATION_STATUS_SQL)
            return result.mappings().all()
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to fetch latest mart station status rows. {exc}") from exc


def run_current_value_baseline_forecast(
    database_url: str,
    horizon_minutes: int = 10,
) -> int:
    latest_status_rows = fetch_latest_station_status_rows(database_url)
    forecast_rows = build_current_value_forecasts(
        latest_status_rows=latest_status_rows,
        horizon_minutes=horizon_minutes,
    )

    return upsert_station_demand_forecasts(
        database_url=database_url,
        rows=forecast_rows,
    )
