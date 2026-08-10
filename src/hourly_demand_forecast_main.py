from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from src.config.settings import Settings, get_settings
from src.loaders.hourly_demand_forecast_loader import (
    upsert_hourly_demand_forecasts,
)
from src.monitoring.hourly_demand_forecast_summary import (
    build_hourly_demand_forecast_summary,
    write_hourly_demand_forecast_summary,
)
from src.predictors.hourly_demand_predictor import (
    PREDICTION_HORIZON_MINUTES,
    build_hourly_demand_forecast_rows,
    fetch_hourly_demand_prediction_inputs,
)


SEOUL_TIMEZONE = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class HourlyDemandForecastRunResult:
    prediction_issued_at: datetime
    forecast_at: datetime
    source_station_rows: int
    upserted_rows: int
    training_data_end_at: datetime | None
    status_counts: dict[str, int]


def run_hourly_demand_forecast_pipeline(
    prediction_issued_at: datetime,
    settings: Settings,
) -> HourlyDemandForecastRunResult:
    _validate_prediction_issued_at(prediction_issued_at)
    forecast_at = prediction_issued_at + timedelta(
        minutes=PREDICTION_HORIZON_MINUTES
    )
    input_set = fetch_hourly_demand_prediction_inputs(
        database_url=settings.database_url,
        prediction_issued_at=prediction_issued_at,
        forecast_at=forecast_at,
    )
    forecast_rows = build_hourly_demand_forecast_rows(
        source_rows=input_set.station_rows,
        prediction_issued_at=prediction_issued_at,
        forecast_at=forecast_at,
        training_data_end_at=input_set.training_data_end_at,
    )
    upserted_rows = upsert_hourly_demand_forecasts(
        settings.database_url,
        forecast_rows,
    )
    status_counts = dict(
        Counter(row["prediction_status"] for row in forecast_rows)
    )
    summary = build_hourly_demand_forecast_summary(
        prediction_issued_at=prediction_issued_at,
        forecast_at=forecast_at,
        forecast_rows=forecast_rows,
        upserted_rows=upserted_rows,
    )
    write_hourly_demand_forecast_summary(summary)

    return HourlyDemandForecastRunResult(
        prediction_issued_at=prediction_issued_at,
        forecast_at=forecast_at,
        source_station_rows=len(input_set.station_rows),
        upserted_rows=upserted_rows,
        training_data_end_at=input_set.training_data_end_at,
        status_counts=status_counts,
    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Predict station rental and return demand for one future hour."
    )
    parser.add_argument(
        "--prediction-issued-at",
        type=_parse_prediction_issued_at,
        help="Logical KST hour in YYYY-MM-DDTHH:00 format.",
    )
    arguments = parser.parse_args(argv)
    prediction_issued_at = (
        arguments.prediction_issued_at or _current_seoul_logical_hour()
    )
    result = run_hourly_demand_forecast_pipeline(
        prediction_issued_at,
        get_settings(),
    )

    print(
        "Prediction issued at: "
        f"{result.prediction_issued_at.isoformat(sep=' ')}"
    )
    print(f"Forecast at: {result.forecast_at.isoformat(sep=' ')}")
    print(f"Source station rows: {result.source_station_rows}")
    print(f"Upserted rows: {result.upserted_rows}")
    print(f"Training data end at: {result.training_data_end_at}")
    print("Status counts:")
    for status, row_count in sorted(result.status_counts.items()):
        print(f"  {status}: {row_count}")


def _parse_prediction_issued_at(value: str) -> datetime:
    try:
        parsed_value = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "Use YYYY-MM-DDTHH:00 format."
        ) from exc
    try:
        _validate_prediction_issued_at(parsed_value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return parsed_value


def _validate_prediction_issued_at(value: datetime) -> None:
    if value.tzinfo is not None:
        raise ValueError(
            "prediction_issued_at must be timezone-naive Asia/Seoul time."
        )
    if value.minute != 0 or value.second != 0 or value.microsecond != 0:
        raise ValueError("prediction_issued_at must be an exact hour.")


def _current_seoul_logical_hour() -> datetime:
    return datetime.now(SEOUL_TIMEZONE).replace(
        minute=0,
        second=0,
        microsecond=0,
        tzinfo=None,
    )


if __name__ == "__main__":
    main()
