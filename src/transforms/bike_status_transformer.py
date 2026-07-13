from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


def transform_bike_status_rows(
    api_rows: list[dict[str, Any]],
    collected_at: datetime,
) -> list[dict[str, Any]]:
    return [
        transform_bike_status_row(api_row, collected_at)
        for api_row in api_rows
    ]


def transform_bike_status_row(
    api_row: dict[str, Any],
    collected_at: datetime,
) -> dict[str, Any]:
    return {
        "station_id": _to_text(api_row.get("stationId")),
        "station_name": _to_text(api_row.get("stationName")),
        "parking_bike_count": _to_int(api_row.get("parkingBikeTotCnt")),
        "rack_count": _to_int(api_row.get("rackTotCnt")),
        "rack_rate": _to_decimal(api_row.get("shared")),
        "latitude": _to_float(api_row.get("stationLatitude")),
        "longitude": _to_float(api_row.get("stationLongitude")),
        "collected_at": collected_at,
    }


def _to_text(value: Any) -> str | None:
    if value is None:
        return None

    text = str(value).strip()
    return text if text else None


def _to_int(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None

    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None

    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None

    try:
        decimal_value = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None

    return decimal_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
