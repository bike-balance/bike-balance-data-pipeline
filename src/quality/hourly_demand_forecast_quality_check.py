from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import get_settings
from src.predictors.hourly_demand_predictor import PREDICTION_HORIZON_MINUTES


QUALITY_SUMMARY_SQL = text(
    """
    WITH station_scope AS (
        SELECT station_id
        FROM mart.latest_station_status
        WHERE station_id IS NOT NULL
          AND BTRIM(station_id) <> ''
          AND UPPER(BTRIM(station_id)) <> 'X'
    ),
    forecast_scope AS (
        SELECT *
        FROM prediction.station_demand_hourly_forecast
        WHERE prediction_issued_at = :prediction_issued_at
          AND forecast_at = :forecast_at
    )
    SELECT
        (SELECT COUNT(*) FROM station_scope) AS valid_station_rows,
        (SELECT COUNT(*) FROM forecast_scope) AS forecast_rows,
        (SELECT COUNT(*) FROM (
            SELECT station_id, prediction_issued_at, forecast_at
            FROM forecast_scope
            GROUP BY station_id, prediction_issued_at, forecast_at
            HAVING COUNT(*) > 1
        ) AS duplicate_keys) AS duplicate_keys,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_status NOT IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND (
                predicted_rental_count IS NULL
                OR predicted_return_count IS NULL
                OR predicted_rental_count < 0
                OR predicted_return_count < 0
            )
        ) AS invalid_available_values,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_status IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND (
                predicted_rental_count IS NOT NULL
                OR predicted_return_count IS NOT NULL
                OR predicted_net_bike_change IS NOT NULL
            )
        ) AS invalid_unavailable_values,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            predicted_net_bike_change IS DISTINCT FROM
                predicted_return_count - predicted_rental_count
        ) AS net_calculation_mismatches,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_horizon_minutes <> :prediction_horizon_minutes
            OR forecast_at <> prediction_issued_at + INTERVAL '6 hours'
        ) AS horizon_mismatches,
        (SELECT COUNT(*) FROM station_scope AS station
            LEFT JOIN forecast_scope AS forecast
                ON forecast.station_id = station.station_id
            WHERE forecast.station_id IS NULL
        ) AS missing_station_rows,
        (SELECT COUNT(*) FROM forecast_scope AS forecast
            LEFT JOIN station_scope AS station
                ON station.station_id = forecast.station_id
            WHERE station.station_id IS NULL
        ) AS unexpected_station_rows,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            model_version <> 'v1'
            OR model_scope <> 'ALL_KNOWN_STATIONS'
            OR weather_forecast_issued_at IS NOT NULL
            OR prediction_status = 'PREDICTED_FORECAST'
        ) AS v1_contract_mismatches,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_status = 'PREDICTED_PROFILE'
        ) AS predicted_profile_rows,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_status = 'FALLBACK_PROFILE'
        ) AS fallback_profile_rows,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_status = 'FALLBACK_SAME_WEEK'
        ) AS fallback_same_week_rows,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_status = 'UNAVAILABLE_NEW_STATION'
        ) AS unavailable_new_station_rows,
        (SELECT COUNT(*) FROM forecast_scope WHERE
            prediction_status = 'UNAVAILABLE_SOURCE_DELAY'
        ) AS unavailable_source_delay_rows,
        (SELECT MIN(training_data_end_at) FROM forecast_scope)
            AS min_training_data_end_at,
        (SELECT MAX(training_data_end_at) FROM forecast_scope)
            AS max_training_data_end_at
    """
)


@dataclass(frozen=True)
class HourlyDemandForecastQualityResult:
    metrics: dict[str, Any]


def inspect_hourly_demand_forecast_quality(
    database_url: str,
    prediction_issued_at: datetime,
) -> HourlyDemandForecastQualityResult:
    forecast_at = prediction_issued_at + timedelta(
        minutes=PREDICTION_HORIZON_MINUTES
    )
    parameters = {
        "prediction_issued_at": prediction_issued_at,
        "forecast_at": forecast_at,
        "prediction_horizon_minutes": PREDICTION_HORIZON_MINUTES,
    }
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            metrics = dict(
                connection.execute(
                    QUALITY_SUMMARY_SQL,
                    parameters,
                ).mappings().one()
            )
    except SQLAlchemyError as exc:
        raise RuntimeError(
            f"Failed to inspect hourly station demand forecast quality. {exc}"
        ) from exc
    finally:
        engine.dispose()
    return HourlyDemandForecastQualityResult(metrics=metrics)


def find_failed_quality_checks(metrics: dict[str, Any]) -> list[str]:
    checks = {
        "forecast_rows": int(metrics["forecast_rows"]) > 0,
        "station_coverage": metrics["forecast_rows"]
        == metrics["valid_station_rows"],
        "duplicate_keys": int(metrics["duplicate_keys"]) == 0,
        "invalid_available_values": (
            int(metrics["invalid_available_values"]) == 0
        ),
        "invalid_unavailable_values": (
            int(metrics["invalid_unavailable_values"]) == 0
        ),
        "net_calculation_mismatches": (
            int(metrics["net_calculation_mismatches"]) == 0
        ),
        "horizon_mismatches": int(metrics["horizon_mismatches"]) == 0,
        "missing_station_rows": int(metrics["missing_station_rows"]) == 0,
        "unexpected_station_rows": int(metrics["unexpected_station_rows"]) == 0,
        "v1_contract_mismatches": int(metrics["v1_contract_mismatches"]) == 0,
        "training_data_end_consistency": (
            metrics["min_training_data_end_at"]
            == metrics["max_training_data_end_at"]
        ),
    }
    return [name for name, passed in checks.items() if not passed]


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Check one hourly station demand forecast serving batch."
    )
    parser.add_argument(
        "--prediction-issued-at",
        type=_parse_prediction_issued_at,
        required=True,
        help="Logical KST hour in YYYY-MM-DDTHH:00 format.",
    )
    arguments = parser.parse_args(argv)
    result = inspect_hourly_demand_forecast_quality(
        get_settings().database_url,
        arguments.prediction_issued_at,
    )

    for name, value in result.metrics.items():
        print(f"{name}: {value}")
    failed_checks = find_failed_quality_checks(result.metrics)
    if failed_checks:
        raise RuntimeError(
            "Hourly demand forecast quality checks failed: "
            + ", ".join(failed_checks)
        )


def _parse_prediction_issued_at(value: str) -> datetime:
    try:
        parsed_value = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "Use YYYY-MM-DDTHH:00 format."
        ) from exc
    if (
        parsed_value.tzinfo is not None
        or parsed_value.minute != 0
        or parsed_value.second != 0
        or parsed_value.microsecond != 0
    ):
        raise argparse.ArgumentTypeError(
            "Use an exact timezone-naive Asia/Seoul hour."
        )
    return parsed_value


if __name__ == "__main__":
    main()
