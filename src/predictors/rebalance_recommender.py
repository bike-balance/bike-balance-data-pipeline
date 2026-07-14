from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.loaders.prediction_loader import upsert_station_rebalance_recommendations
from src.predictors.baseline_predictor import MODEL_NAME, MODEL_VERSION


LOW_BIKE_THRESHOLD = 3
TARGET_MIN_BIKES = 5
HIGH_RACK_RATE_THRESHOLD = 90.0

SELECT_LATEST_BASELINE_FORECAST_SQL = text(
    """
    SELECT
        id AS forecast_id,
        station_id,
        station_name,
        forecast_target_at,
        predicted_parking_bike_count,
        predicted_rack_rate
    FROM prediction.station_demand_forecast
    WHERE model_name = :model_name
      AND model_version = :model_version
      AND forecast_target_at = (
          SELECT MAX(forecast_target_at)
          FROM prediction.station_demand_forecast
          WHERE model_name = :model_name
            AND model_version = :model_version
      )
    ORDER BY station_id
    """
)


def build_rebalance_recommendations(
    forecast_rows: list[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    recommendation_rows: list[dict[str, Any]] = []

    for row in forecast_rows:
        predicted_bikes = _to_float(row["predicted_parking_bike_count"])
        predicted_rack_rate = _to_float(row["predicted_rack_rate"])
        recommendation_type, recommended_bike_count, reason = _decide_recommendation(
            predicted_bikes=predicted_bikes,
            predicted_rack_rate=predicted_rack_rate,
        )

        recommendation_rows.append(
            {
                "forecast_id": row["forecast_id"],
                "station_id": row["station_id"],
                "station_name": row["station_name"],
                "recommendation_type": recommendation_type,
                "recommended_bike_count": recommended_bike_count,
                "reason": reason,
                "forecast_target_at": row["forecast_target_at"],
            }
        )

    return recommendation_rows


def fetch_latest_baseline_forecast_rows(database_url: str) -> list[Mapping[str, Any]]:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            result = connection.execute(
                SELECT_LATEST_BASELINE_FORECAST_SQL,
                {
                    "model_name": MODEL_NAME,
                    "model_version": MODEL_VERSION,
                },
            )
            return result.mappings().all()
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to fetch latest baseline forecast rows. {exc}") from exc


def run_baseline_rebalance_recommendations(database_url: str) -> int:
    forecast_rows = fetch_latest_baseline_forecast_rows(database_url)
    recommendation_rows = build_rebalance_recommendations(forecast_rows)

    return upsert_station_rebalance_recommendations(
        database_url=database_url,
        rows=recommendation_rows,
    )


def _decide_recommendation(
    predicted_bikes: float | None,
    predicted_rack_rate: float | None,
) -> tuple[str, int, str]:
    if predicted_bikes is not None and predicted_bikes <= LOW_BIKE_THRESHOLD:
        add_count = max(1, TARGET_MIN_BIKES - round(predicted_bikes))
        return (
            "ADD_BIKES",
            add_count,
            f"predicted bike count is {predicted_bikes}, below threshold {LOW_BIKE_THRESHOLD}",
        )

    if (
        predicted_rack_rate is not None
        and predicted_rack_rate >= HIGH_RACK_RATE_THRESHOLD
    ):
        return (
            "REMOVE_BIKES",
            3,
            f"predicted rack rate is {predicted_rack_rate}, above threshold {HIGH_RACK_RATE_THRESHOLD}",
        )

    return (
        "HOLD",
        0,
        "predicted bike count and rack rate are within baseline thresholds",
    )


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)
