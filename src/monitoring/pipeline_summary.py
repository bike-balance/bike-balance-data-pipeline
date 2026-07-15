from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SUMMARY_FILE_PATH = PROJECT_ROOT / "logs" / "latest_pipeline_summary.json"
TABLE_NAME = "raw.bike_station_status"

NULL_CHECK_COLUMNS = (
    "station_id",
    "station_name",
    "parking_bike_count",
    "rack_count",
    "rack_rate",
    "latitude",
    "longitude",
    "collected_at",
)


def build_pipeline_summary(
    *,
    collected_at: datetime,
    collected_rows: int,
    transformed_rows: Sequence[Mapping[str, Any]],
    inserted_rows: int,
    staged_rows: int,
    mart_rows: int,
    forecast_rows: int,
    recommendation_rows: int,
) -> dict[str, Any]:
    period = _format_datetime(collected_at)

    return {
        "pipeline_name": "Bike Balance ETL",
        "status": "success",
        "table": TABLE_NAME,
        "rows": inserted_rows,
        "period_start": period,
        "period_end": period,
        "null_rows": count_rows_with_null_values(transformed_rows),
        "metrics": {
            "collected_rows": collected_rows,
            "transformed_rows": len(transformed_rows),
            "inserted_rows": inserted_rows,
            "staged_rows": staged_rows,
            "mart_rows": mart_rows,
            "forecast_rows": forecast_rows,
            "recommendation_rows": recommendation_rows,
        },
        "generated_at": _format_datetime(datetime.now()),
    }


def write_pipeline_summary(summary: Mapping[str, Any]) -> Path:
    SUMMARY_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_FILE_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return SUMMARY_FILE_PATH


def load_latest_pipeline_summary() -> dict[str, Any] | None:
    if not SUMMARY_FILE_PATH.exists():
        return None

    try:
        return json.loads(SUMMARY_FILE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def count_rows_with_null_values(rows: Sequence[Mapping[str, Any]]) -> int:
    return sum(
        1
        for row in rows
        if any(_is_empty(row.get(column)) for column in NULL_CHECK_COLUMNS)
    )


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return False


def _format_datetime(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat(sep=" ")
