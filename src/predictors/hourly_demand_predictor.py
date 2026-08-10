from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


PREDICTION_HORIZON_MINUTES = 360
MODEL_VERSION = "v1"
MODEL_SCOPE = "ALL_KNOWN_STATIONS"
PRIMARY_MODEL_NAME = "peak_safe_weekday_hour_profile"
PROFILE_FALLBACK_MODEL_NAME = "weekday_hour_profile_fallback"
SAME_WEEK_FALLBACK_MODEL_NAME = "same_week_demand_fallback"

PREDICTED_PROFILE = "PREDICTED_PROFILE"
FALLBACK_PROFILE = "FALLBACK_PROFILE"
FALLBACK_SAME_WEEK = "FALLBACK_SAME_WEEK"
UNAVAILABLE_NEW_STATION = "UNAVAILABLE_NEW_STATION"
UNAVAILABLE_SOURCE_DELAY = "UNAVAILABLE_SOURCE_DELAY"

PROFILE_MINIMUM_AGE_DAYS = 28
PROFILE_MINIMUM_COMPLETE_DAYS = 4
PEAK_SAFE_THRESHOLD = Decimal("5")
SAME_WEEK_WEIGHT = Decimal("0.25")
PROFILE_WEIGHT = Decimal("0.75")
COUNT_PRECISION = Decimal("0.01")


SELECT_HOURLY_DEMAND_INPUTS_SQL = text(
    """
    WITH complete_dates AS MATERIALIZED (
        SELECT
            demand_at::DATE AS demand_date,
            MAX(demand_at) AS day_end_at
        FROM mart.station_demand_5min
        WHERE demand_at::DATE < CAST(:prediction_issued_at AS DATE)
        GROUP BY demand_at::DATE
        HAVING COUNT(DISTINCT demand_at) = 288
    ),
    training_context AS (
        SELECT
            MAX(demand_date) AS latest_complete_date,
            MAX(day_end_at) AS training_data_end_at
        FROM complete_dates
    ),
    station_scope AS MATERIALIZED (
        SELECT station_id, station_name
        FROM mart.latest_station_status
        WHERE station_id IS NOT NULL
          AND BTRIM(station_id) <> ''
          AND UPPER(BTRIM(station_id)) <> 'X'
    ),
    first_valid_demand AS MATERIALIZED (
        SELECT
            demand.station_id,
            MIN(complete.demand_date) AS first_valid_demand_date
        FROM mart.station_demand_5min AS demand
        JOIN complete_dates AS complete
            ON complete.demand_date = demand.demand_at::DATE
        WHERE demand.station_id IS NOT NULL
          AND BTRIM(demand.station_id) <> ''
          AND UPPER(BTRIM(demand.station_id)) <> 'X'
          AND demand.rental_count + demand.return_count > 0
        GROUP BY demand.station_id
    ),
    profile_dates AS MATERIALIZED (
        SELECT demand_date
        FROM complete_dates
        WHERE EXTRACT(ISODOW FROM demand_date) = :target_isodow
    ),
    station_profile_hourly AS MATERIALIZED (
        SELECT
            demand.station_id,
            profile_date.demand_date,
            SUM(demand.rental_count) AS rental_count,
            SUM(demand.return_count) AS return_count
        FROM mart.station_demand_5min AS demand
        JOIN profile_dates AS profile_date
            ON profile_date.demand_date = demand.demand_at::DATE
        WHERE EXTRACT(HOUR FROM demand.demand_at) = :target_hour
        GROUP BY demand.station_id, profile_date.demand_date
    ),
    profile_stats AS MATERIALIZED (
        SELECT
            station.station_id,
            first_valid.first_valid_demand_date,
            COUNT(profile_date.demand_date) AS profile_complete_day_count,
            AVG(COALESCE(hourly.rental_count, 0)) FILTER (
                WHERE profile_date.demand_date IS NOT NULL
            ) AS profile_rental_average,
            AVG(COALESCE(hourly.return_count, 0)) FILTER (
                WHERE profile_date.demand_date IS NOT NULL
            ) AS profile_return_average
        FROM station_scope AS station
        LEFT JOIN first_valid_demand AS first_valid
            ON first_valid.station_id = station.station_id
        LEFT JOIN profile_dates AS profile_date
            ON profile_date.demand_date >= first_valid.first_valid_demand_date
        LEFT JOIN station_profile_hourly AS hourly
            ON hourly.station_id = station.station_id
           AND hourly.demand_date = profile_date.demand_date
        GROUP BY station.station_id, first_valid.first_valid_demand_date
    ),
    same_week_context AS (
        SELECT EXISTS (
            SELECT 1
            FROM complete_dates
            WHERE demand_date = CAST(:same_week_at AS DATE)
        ) AS is_complete
    ),
    same_week_hourly AS MATERIALIZED (
        SELECT
            demand.station_id,
            SUM(demand.rental_count) AS rental_count,
            SUM(demand.return_count) AS return_count
        FROM mart.station_demand_5min AS demand
        WHERE demand.demand_at >= :same_week_at
          AND demand.demand_at < :same_week_at + INTERVAL '1 hour'
        GROUP BY demand.station_id
    )
    SELECT
        station.station_id,
        station.station_name,
        profile.first_valid_demand_date,
        training.latest_complete_date,
        training.training_data_end_at,
        profile.profile_complete_day_count,
        profile.profile_rental_average,
        profile.profile_return_average,
        same_week_context.is_complete AS same_week_date_complete,
        CASE
            WHEN same_week_context.is_complete
                THEN COALESCE(same_week.rental_count, 0)
            ELSE NULL
        END AS same_week_rental_count,
        CASE
            WHEN same_week_context.is_complete
                THEN COALESCE(same_week.return_count, 0)
            ELSE NULL
        END AS same_week_return_count
    FROM station_scope AS station
    LEFT JOIN profile_stats AS profile
        ON profile.station_id = station.station_id
    LEFT JOIN same_week_hourly AS same_week
        ON same_week.station_id = station.station_id
    CROSS JOIN training_context AS training
    CROSS JOIN same_week_context
    ORDER BY station.station_id
    """
)


@dataclass(frozen=True)
class HourlyDemandInputSet:
    station_rows: list[Mapping[str, Any]]
    training_data_end_at: datetime | None


def fetch_hourly_demand_prediction_inputs(
    database_url: str,
    prediction_issued_at: datetime,
    forecast_at: datetime,
) -> HourlyDemandInputSet:
    parameters = {
        "prediction_issued_at": prediction_issued_at,
        "target_isodow": forecast_at.isoweekday(),
        "target_hour": forecast_at.hour,
        "same_week_at": forecast_at - timedelta(days=7),
    }
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            station_rows = connection.execute(
                SELECT_HOURLY_DEMAND_INPUTS_SQL,
                parameters,
            ).mappings().all()
    except SQLAlchemyError as exc:
        raise RuntimeError(
            f"Failed to fetch hourly station demand prediction inputs. {exc}"
        ) from exc
    finally:
        engine.dispose()

    training_data_end_at = (
        station_rows[0].get("training_data_end_at") if station_rows else None
    )
    return HourlyDemandInputSet(
        station_rows=station_rows,
        training_data_end_at=training_data_end_at,
    )


def build_hourly_demand_forecast_rows(
    source_rows: Sequence[Mapping[str, Any]],
    prediction_issued_at: datetime,
    forecast_at: datetime,
    training_data_end_at: datetime | None,
) -> list[dict[str, Any]]:
    _validate_prediction_times(prediction_issued_at, forecast_at)

    return [
        _build_station_forecast_row(
            source_row,
            prediction_issued_at,
            forecast_at,
            training_data_end_at,
        )
        for source_row in source_rows
    ]


def calculate_peak_safe_prediction(
    same_week_count: Any,
    profile_average: Any,
) -> Decimal:
    same_week = _to_decimal(same_week_count)
    profile = _to_decimal(profile_average)
    if same_week is None or profile is None:
        raise ValueError("same_week_count and profile_average are required.")

    if same_week >= PEAK_SAFE_THRESHOLD:
        predicted_count = same_week
    else:
        predicted_count = (
            same_week * SAME_WEEK_WEIGHT + profile * PROFILE_WEIGHT
        )
    return _normalize_count(predicted_count)


def determine_prediction_status(
    *,
    profile_available: bool,
    same_week_available: bool,
    is_new_station: bool,
) -> str:
    if profile_available and same_week_available:
        return PREDICTED_PROFILE
    if profile_available:
        return FALLBACK_PROFILE
    if same_week_available:
        return FALLBACK_SAME_WEEK
    if is_new_station:
        return UNAVAILABLE_NEW_STATION
    return UNAVAILABLE_SOURCE_DELAY


def _build_station_forecast_row(
    source_row: Mapping[str, Any],
    prediction_issued_at: datetime,
    forecast_at: datetime,
    training_data_end_at: datetime | None,
) -> dict[str, Any]:
    first_valid_date = source_row.get("first_valid_demand_date")
    latest_complete_date = source_row.get("latest_complete_date")
    profile_day_count = int(source_row.get("profile_complete_day_count") or 0)

    has_minimum_age = _has_minimum_profile_age(
        first_valid_date,
        latest_complete_date,
    )
    profile_available = (
        has_minimum_age
        and profile_day_count >= PROFILE_MINIMUM_COMPLETE_DAYS
        and source_row.get("profile_rental_average") is not None
        and source_row.get("profile_return_average") is not None
    )
    same_week_available = bool(source_row.get("same_week_date_complete"))
    is_new_station = first_valid_date is None or not has_minimum_age

    prediction_status = determine_prediction_status(
        profile_available=profile_available,
        same_week_available=same_week_available,
        is_new_station=is_new_station,
    )
    rental_count, return_count = _calculate_counts(
        prediction_status,
        source_row,
    )
    model_name = _model_name_for_status(prediction_status)

    return {
        "station_id": source_row["station_id"],
        "station_name": source_row.get("station_name"),
        "prediction_issued_at": prediction_issued_at,
        "forecast_at": forecast_at,
        "prediction_horizon_minutes": PREDICTION_HORIZON_MINUTES,
        "predicted_rental_count": rental_count,
        "predicted_return_count": return_count,
        "model_name": model_name,
        "model_version": MODEL_VERSION,
        "model_scope": MODEL_SCOPE,
        "prediction_status": prediction_status,
        "status_reason": _status_reason(prediction_status),
        "training_data_end_at": training_data_end_at,
        "weather_forecast_issued_at": None,
    }


def _calculate_counts(
    prediction_status: str,
    source_row: Mapping[str, Any],
) -> tuple[Decimal | None, Decimal | None]:
    if prediction_status == PREDICTED_PROFILE:
        return (
            calculate_peak_safe_prediction(
                source_row.get("same_week_rental_count"),
                source_row.get("profile_rental_average"),
            ),
            calculate_peak_safe_prediction(
                source_row.get("same_week_return_count"),
                source_row.get("profile_return_average"),
            ),
        )
    if prediction_status == FALLBACK_PROFILE:
        return (
            _normalize_count(source_row.get("profile_rental_average")),
            _normalize_count(source_row.get("profile_return_average")),
        )
    if prediction_status == FALLBACK_SAME_WEEK:
        return (
            _normalize_count(source_row.get("same_week_rental_count")),
            _normalize_count(source_row.get("same_week_return_count")),
        )
    return None, None


def _model_name_for_status(prediction_status: str) -> str:
    if prediction_status == FALLBACK_PROFILE:
        return PROFILE_FALLBACK_MODEL_NAME
    if prediction_status == FALLBACK_SAME_WEEK:
        return SAME_WEEK_FALLBACK_MODEL_NAME
    return PRIMARY_MODEL_NAME


def _status_reason(prediction_status: str) -> str:
    reasons = {
        PREDICTED_PROFILE: (
            "four-week profile and complete same-week demand are available"
        ),
        FALLBACK_PROFILE: (
            "same-week source date is missing or incomplete; used weekday-hour profile"
        ),
        FALLBACK_SAME_WEEK: (
            "four-week profile history is insufficient; used complete same-week demand"
        ),
        UNAVAILABLE_NEW_STATION: (
            "station has insufficient demand history and no complete same-week input"
        ),
        UNAVAILABLE_SOURCE_DELAY: (
            "profile and complete same-week source inputs are unavailable"
        ),
    }
    return reasons[prediction_status]


def _has_minimum_profile_age(
    first_valid_date: Any,
    latest_complete_date: Any,
) -> bool:
    if not isinstance(first_valid_date, date) or not isinstance(
        latest_complete_date,
        date,
    ):
        return False
    return (
        latest_complete_date - first_valid_date
    ).days >= PROFILE_MINIMUM_AGE_DAYS


def _validate_prediction_times(
    prediction_issued_at: datetime,
    forecast_at: datetime,
) -> None:
    if prediction_issued_at.tzinfo is not None or forecast_at.tzinfo is not None:
        raise ValueError("prediction timestamps must be timezone-naive Asia/Seoul time.")
    if (
        prediction_issued_at.minute != 0
        or prediction_issued_at.second != 0
        or prediction_issued_at.microsecond != 0
    ):
        raise ValueError("prediction_issued_at must be an exact hour.")
    expected_forecast_at = prediction_issued_at + timedelta(
        minutes=PREDICTION_HORIZON_MINUTES
    )
    if forecast_at != expected_forecast_at:
        raise ValueError("forecast_at must be prediction_issued_at plus 360 minutes.")


def _normalize_count(value: Any) -> Decimal:
    decimal_value = _to_decimal(value)
    if decimal_value is None:
        raise ValueError("prediction count input is required.")
    return max(decimal_value, Decimal("0")).quantize(
        COUNT_PRECISION,
        rounding=ROUND_HALF_UP,
    )


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))
