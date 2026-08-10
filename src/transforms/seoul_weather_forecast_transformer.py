from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any


NUMERIC_CATEGORIES = {
    "TMP",
    "TMN",
    "TMX",
    "UUU",
    "VVV",
    "VEC",
    "WSD",
    "POP",
    "REH",
    "WAV",
}
PRECIPITATION_CATEGORY = "PCP"
SNOWFALL_CATEGORY = "SNO"
EXPLICIT_NO_PRECIPITATION = {
    "0",
    "0.0",
    "0mm",
    "0.0mm",
    "강수없음",
    "강수 없음",
}
EXPLICIT_NO_SNOWFALL = {
    "0",
    "0.0",
    "0cm",
    "0.0cm",
    "강설없음",
    "강설 없음",
    "적설없음",
    "적설 없음",
}
EXACT_AMOUNT_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)\s*(mm|cm)$", re.IGNORECASE)
SOURCE_MISSING_SENTINELS = (-99.0, -999.0, -999.9)
SOURCE_MISSING_TOLERANCE = 0.001


def transform_seoul_weather_forecast_rows(
    source_rows: Sequence[Mapping[str, Any]],
    requested_forecast_issued_at: datetime,
) -> list[dict[str, Any]]:
    return [
        transform_seoul_weather_forecast_row(
            source_row,
            requested_forecast_issued_at,
            source_row_number,
        )
        for source_row_number, source_row in enumerate(source_rows, start=1)
    ]


def transform_seoul_weather_forecast_row(
    source_row: Mapping[str, Any],
    requested_forecast_issued_at: datetime,
    source_row_number: int,
) -> dict[str, Any]:
    base_date_raw = _to_text(source_row.get("baseDate"))
    base_time_raw = _to_text(source_row.get("baseTime"))
    forecast_date_raw = _to_text(source_row.get("fcstDate"))
    forecast_time_raw = _to_text(source_row.get("fcstTime"))
    grid_x_raw = _to_text(source_row.get("nx"))
    grid_y_raw = _to_text(source_row.get("ny"))
    category_raw = _to_text(source_row.get("category"))

    return {
        "requested_forecast_issued_at": requested_forecast_issued_at,
        "source_row_number": source_row_number,
        "source_forecast_key": _build_source_forecast_key(
            requested_forecast_issued_at,
            source_row_number,
            base_date_raw,
            base_time_raw,
            forecast_date_raw,
            forecast_time_raw,
            grid_x_raw,
            grid_y_raw,
            category_raw,
        ),
        "base_date_raw": base_date_raw,
        "base_time_raw": base_time_raw,
        "forecast_date_raw": forecast_date_raw,
        "forecast_time_raw": forecast_time_raw,
        "grid_x_raw": grid_x_raw,
        "grid_y_raw": grid_y_raw,
        "category_raw": category_raw,
        "forecast_value_raw": _to_text(source_row.get("fcstValue")),
    }


def build_cleaned_seoul_weather_forecast_rows(
    raw_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    return [build_cleaned_seoul_weather_forecast_row(row) for row in raw_rows]


def build_cleaned_seoul_weather_forecast_row(
    raw_row: Mapping[str, Any],
) -> dict[str, Any]:
    requested_issued_at = raw_row.get("requested_forecast_issued_at")
    base_date_raw = _to_text(raw_row.get("base_date_raw"))
    base_time_raw = _to_text(raw_row.get("base_time_raw"))
    forecast_date_raw = _to_text(raw_row.get("forecast_date_raw"))
    forecast_time_raw = _to_text(raw_row.get("forecast_time_raw"))
    category = (_to_text(raw_row.get("category_raw")) or "").upper() or None
    forecast_value_raw = _to_text(raw_row.get("forecast_value_raw"))

    forecast_issued_at = _parse_kma_datetime(base_date_raw, base_time_raw)
    forecast_at = _parse_kma_datetime(forecast_date_raw, forecast_time_raw)
    grid_x = _to_int(raw_row.get("grid_x_raw"))
    grid_y = _to_int(raw_row.get("grid_y_raw"))
    numeric_value = _normalize_numeric_value(category, forecast_value_raw)

    validation_messages = _build_validation_messages(
        requested_issued_at=requested_issued_at,
        forecast_issued_at=forecast_issued_at,
        forecast_at=forecast_at,
        grid_x=grid_x,
        grid_y=grid_y,
        category=category,
        forecast_value_raw=forecast_value_raw,
        numeric_value=numeric_value,
    )

    return {
        "source_forecast_key": raw_row.get("source_forecast_key"),
        "forecast_value_raw": forecast_value_raw,
        "forecast_issued_at": forecast_issued_at,
        "forecast_at": forecast_at,
        "grid_x": grid_x,
        "grid_y": grid_y,
        "category": category,
        "numeric_value": numeric_value,
        "normalized_value_text": forecast_value_raw,
        "is_valid": not validation_messages,
        "validation_message": "; ".join(validation_messages) or None,
    }


def _build_source_forecast_key(
    requested_forecast_issued_at: datetime,
    source_row_number: int,
    base_date: str | None,
    base_time: str | None,
    forecast_date: str | None,
    forecast_time: str | None,
    grid_x: str | None,
    grid_y: str | None,
    category: str | None,
) -> str:
    required_values = (
        base_date,
        base_time,
        forecast_date,
        forecast_time,
        grid_x,
        grid_y,
        category,
    )
    if all(required_values):
        return ":".join(str(value) for value in required_values)
    return f"{requested_forecast_issued_at.isoformat()}:row:{source_row_number}"


def _parse_kma_datetime(date_value: str | None, time_value: str | None) -> datetime | None:
    if date_value is None or time_value is None:
        return None

    normalized_time = time_value.zfill(4)
    try:
        parsed_value = datetime.strptime(
            f"{date_value}{normalized_time}",
            "%Y%m%d%H%M",
        )
    except ValueError:
        return None

    if parsed_value.minute != 0 or parsed_value.second != 0:
        return None
    return parsed_value


def _normalize_numeric_value(
    category: str | None,
    raw_value: str | None,
) -> float | None:
    if _is_source_missing_sentinel(raw_value):
        return None
    if category in NUMERIC_CATEGORIES:
        return _to_float(raw_value)
    if category == PRECIPITATION_CATEGORY:
        return _parse_amount(raw_value, EXPLICIT_NO_PRECIPITATION, "mm")
    if category == SNOWFALL_CATEGORY:
        return _parse_amount(raw_value, EXPLICIT_NO_SNOWFALL, "cm")
    return None


def _parse_amount(
    raw_value: str | None,
    explicit_zero_values: set[str],
    expected_unit: str,
) -> float | None:
    if raw_value is None:
        return None

    compact_value = raw_value.replace(" ", "")
    if compact_value in explicit_zero_values:
        return 0.0

    match = EXACT_AMOUNT_PATTERN.fullmatch(raw_value.strip())
    if match is not None and match.group(2).lower() == expected_unit:
        return float(match.group(1))

    numeric_value = _to_float(raw_value)
    if numeric_value is None or numeric_value < 0:
        return None
    return numeric_value


def _build_validation_messages(
    requested_issued_at: Any,
    forecast_issued_at: datetime | None,
    forecast_at: datetime | None,
    grid_x: int | None,
    grid_y: int | None,
    category: str | None,
    forecast_value_raw: str | None,
    numeric_value: float | None,
) -> list[str]:
    messages: list[str] = []

    if forecast_issued_at is None:
        messages.append("forecast_issued_at is missing or invalid")
    elif (
        isinstance(requested_issued_at, datetime)
        and forecast_issued_at != requested_issued_at.replace(tzinfo=None)
    ):
        messages.append("forecast_issued_at does not match requested issue time")

    if forecast_at is None:
        messages.append("forecast_at is missing, invalid, or not an exact hour")
    elif forecast_issued_at is not None and forecast_at <= forecast_issued_at:
        messages.append("forecast_at must be later than forecast_issued_at")

    if grid_x is None or grid_x <= 0:
        messages.append("grid_x is missing or invalid")
    if grid_y is None or grid_y <= 0:
        messages.append("grid_y is missing or invalid")
    if category is None:
        messages.append("category is missing")
    if forecast_value_raw is None and category not in {
        PRECIPITATION_CATEGORY,
        SNOWFALL_CATEGORY,
    }:
        messages.append("forecast value is missing")

    is_missing_sentinel = _is_source_missing_sentinel(forecast_value_raw)
    if is_missing_sentinel:
        messages.append("forecast value uses a source missing-value sentinel")
    elif category in NUMERIC_CATEGORIES and forecast_value_raw is not None:
        if numeric_value is None:
            messages.append(f"{category} forecast value is not numeric")
    if category in {"POP", "REH"} and numeric_value is not None:
        if not 0 <= numeric_value <= 100:
            messages.append(f"{category} forecast value is outside 0..100")
    if category == "WSD" and numeric_value is not None and numeric_value < 0:
        messages.append("WSD forecast value is negative")
    if category in {PRECIPITATION_CATEGORY, SNOWFALL_CATEGORY}:
        if numeric_value is not None and numeric_value < 0:
            messages.append(f"{category} forecast value is negative")

    return messages


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None

    try:
        return float(Decimal(value.replace(",", "")))
    except (InvalidOperation, ValueError):
        return None


def _is_source_missing_sentinel(value: str | None) -> bool:
    numeric_value = _to_float(value)
    if numeric_value is None:
        return False
    return any(
        abs(numeric_value - sentinel) <= SOURCE_MISSING_TOLERANCE
        for sentinel in SOURCE_MISSING_SENTINELS
    )


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_text(value: Any) -> str | None:
    if value is None:
        return None
    normalized_value = str(value).strip()
    return normalized_value or None
