from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


UPSERT_HOURLY_DEMAND_FORECAST_SQL = text(
    """
    INSERT INTO prediction.station_demand_hourly_forecast (
        station_id,
        station_name,
        prediction_issued_at,
        forecast_at,
        prediction_horizon_minutes,
        predicted_rental_count,
        predicted_return_count,
        model_name,
        model_version,
        model_scope,
        prediction_status,
        status_reason,
        training_data_end_at,
        weather_forecast_issued_at
    )
    VALUES (
        :station_id,
        :station_name,
        :prediction_issued_at,
        :forecast_at,
        :prediction_horizon_minutes,
        :predicted_rental_count,
        :predicted_return_count,
        :model_name,
        :model_version,
        :model_scope,
        :prediction_status,
        :status_reason,
        :training_data_end_at,
        :weather_forecast_issued_at
    )
    ON CONFLICT (station_id, prediction_issued_at, forecast_at)
    DO UPDATE SET
        station_name = EXCLUDED.station_name,
        prediction_horizon_minutes = EXCLUDED.prediction_horizon_minutes,
        predicted_rental_count = EXCLUDED.predicted_rental_count,
        predicted_return_count = EXCLUDED.predicted_return_count,
        model_name = EXCLUDED.model_name,
        model_version = EXCLUDED.model_version,
        model_scope = EXCLUDED.model_scope,
        prediction_status = EXCLUDED.prediction_status,
        status_reason = EXCLUDED.status_reason,
        training_data_end_at = EXCLUDED.training_data_end_at,
        weather_forecast_issued_at = EXCLUDED.weather_forecast_issued_at,
        updated_at = CURRENT_TIMESTAMP
    """
)


def upsert_hourly_demand_forecasts(
    database_url: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    if not rows:
        return 0

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            result = connection.execute(
                UPSERT_HOURLY_DEMAND_FORECAST_SQL,
                list(rows),
            )
    except SQLAlchemyError as exc:
        raise RuntimeError(
            f"Failed to upsert hourly station demand forecasts. {exc}"
        ) from exc
    finally:
        engine.dispose()

    return result.rowcount if result.rowcount is not None else len(rows)
