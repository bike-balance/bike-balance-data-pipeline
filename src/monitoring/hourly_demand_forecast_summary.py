from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SUMMARY_FILE_PATH = PROJECT_ROOT / "logs" / "latest_hourly_demand_forecast.json"
TABLE_NAME = "prediction.station_demand_hourly_forecast"
PREDICTION_STATUSES = (
    "PREDICTED_PROFILE",
    "PREDICTED_FORECAST",
    "FALLBACK_PROFILE",
    "FALLBACK_SAME_WEEK",
    "UNAVAILABLE_NEW_STATION",
    "UNAVAILABLE_SOURCE_DELAY",
)


def build_hourly_demand_forecast_summary(
    *,
    prediction_issued_at: datetime,
    forecast_at: datetime,
    forecast_rows: Sequence[Mapping[str, Any]],
    upserted_rows: int,
) -> dict[str, Any]:
    observed_counts = Counter(
        str(row.get("prediction_status")) for row in forecast_rows
    )
    return {
        "pipeline_name": "Hourly Station Demand Forecast",
        "status": "success",
        "table": TABLE_NAME,
        "rows": upserted_rows,
        "prediction_issued_at": _format_datetime(prediction_issued_at),
        "forecast_at": _format_datetime(forecast_at),
        "status_counts": {
            status: observed_counts.get(status, 0)
            for status in PREDICTION_STATUSES
        },
        "generated_at": _format_datetime(datetime.now()),
    }


def write_hourly_demand_forecast_summary(
    summary: Mapping[str, Any],
) -> Path:
    SUMMARY_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_FILE_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return SUMMARY_FILE_PATH


def load_hourly_demand_forecast_summary() -> dict[str, Any] | None:
    if not SUMMARY_FILE_PATH.exists():
        return None
    try:
        return json.loads(SUMMARY_FILE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _format_datetime(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat(sep=" ")
