from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo


SEOUL_TIMEZONE = ZoneInfo("Asia/Seoul")


def transform_seoul_weather_rows(
    source_rows: Sequence[Mapping[str, Any]],
    source_date: date,
) -> list[dict[str, Any]]:
    return [
        transform_seoul_weather_row(source_row, source_date, row_number)
        for row_number, source_row in enumerate(source_rows, start=1)
    ]


def transform_seoul_weather_row(
    source_row: Mapping[str, Any],
    source_date: date,
    source_row_number: int,
) -> dict[str, Any]:
    weather_at_raw = _to_text(source_row.get("tm"))
    weather_station_id_raw = _to_text(source_row.get("stnId"))

    return {
        "source_date": source_date,
        "source_row_number": source_row_number,
        "source_observation_key": _build_source_observation_key(
            source_date,
            source_row_number,
            weather_station_id_raw,
            weather_at_raw,
        ),
        "weather_at_raw": weather_at_raw,
        "weather_station_id_raw": weather_station_id_raw,
        "weather_station_name_raw": _to_text(source_row.get("stnNm")),
        "temperature_c_raw": _to_text(source_row.get("ta")),
        "precipitation_mm_raw": _to_text(source_row.get("rn")),
        "humidity_pct_raw": _to_text(source_row.get("hm")),
        "wind_speed_mps_raw": _to_text(source_row.get("ws")),
        "snowfall_cm_raw": _to_text(source_row.get("hr3Fhsc")),
        "weather_condition_raw": _to_text(source_row.get("dmstMtphNo")),
    }


def build_cleaned_seoul_weather_rows(
    raw_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    return [build_cleaned_seoul_weather_row(raw_row) for raw_row in raw_rows]


def build_cleaned_seoul_weather_row(raw_row: Mapping[str, Any]) -> dict[str, Any]:
    source_date = raw_row.get("source_date")
    weather_at_raw = _to_text(raw_row.get("weather_at_raw"))
    temperature_raw = _to_text(raw_row.get("temperature_c_raw"))
    precipitation_raw = _to_text(raw_row.get("precipitation_mm_raw"))
    humidity_raw = _to_text(raw_row.get("humidity_pct_raw"))
    wind_speed_raw = _to_text(raw_row.get("wind_speed_mps_raw"))
    snowfall_raw = _to_text(raw_row.get("snowfall_cm_raw"))

    weather_at = _parse_weather_at(weather_at_raw)
    temperature_c = _to_float(temperature_raw)
    precipitation_mm = _to_float(precipitation_raw)
    humidity_pct = _to_float(humidity_raw)
    wind_speed_mps = _to_float(wind_speed_raw)
    snowfall_cm = _to_float(snowfall_raw)

    validation_messages = _build_validation_messages(
        source_date=source_date,
        weather_at_raw=weather_at_raw,
        weather_at=weather_at,
        weather_station_id=_to_text(raw_row.get("weather_station_id_raw")),
        numeric_values=(
            ("temperature_c", temperature_raw, temperature_c),
            ("precipitation_mm", precipitation_raw, precipitation_mm),
            ("humidity_pct", humidity_raw, humidity_pct),
            ("wind_speed_mps", wind_speed_raw, wind_speed_mps),
            ("snowfall_cm", snowfall_raw, snowfall_cm),
        ),
        precipitation_mm=precipitation_mm,
        humidity_pct=humidity_pct,
        wind_speed_mps=wind_speed_mps,
        snowfall_cm=snowfall_cm,
    )

    return {
        "source_observation_key": raw_row.get("source_observation_key"),
        "weather_at": weather_at,
        "weather_station_id": _to_text(raw_row.get("weather_station_id_raw")),
        "weather_station_name": _to_text(raw_row.get("weather_station_name_raw")),
        "temperature_c": temperature_c,
        "precipitation_mm": precipitation_mm,
        "humidity_pct": humidity_pct,
        "wind_speed_mps": wind_speed_mps,
        "snowfall_cm": snowfall_cm,
        "weather_condition": _to_text(raw_row.get("weather_condition_raw")),
        "is_valid": not validation_messages,
        "validation_message": "; ".join(validation_messages) or None,
    }


def _build_source_observation_key(
    source_date: date,
    source_row_number: int,
    station_id: str | None,
    weather_at: str | None,
) -> str:
    if station_id and weather_at:
        return f"{station_id}:{weather_at}"
    return f"{source_date.isoformat()}:row:{source_row_number}"


def _parse_weather_at(value: str | None) -> datetime | None:
    if value is None:
        return None

    try:
        parsed_value = datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return None

    if parsed_value.minute != 0 or parsed_value.second != 0:
        return None

    localized_value = parsed_value.replace(tzinfo=SEOUL_TIMEZONE)
    return localized_value.replace(tzinfo=None)


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None

    try:
        return float(Decimal(value.replace(",", "")))
    except (InvalidOperation, ValueError):
        return None


def _to_text(value: Any) -> str | None:
    if value is None:
        return None

    normalized_value = str(value).strip()
    return normalized_value or None


def _build_validation_messages(
    source_date: Any,
    weather_at_raw: str | None,
    weather_at: datetime | None,
    weather_station_id: str | None,
    numeric_values: tuple[tuple[str, str | None, float | None], ...],
    precipitation_mm: float | None,
    humidity_pct: float | None,
    wind_speed_mps: float | None,
    snowfall_cm: float | None,
) -> list[str]:
    messages: list[str] = []

    if weather_station_id is None:
        messages.append("weather_station_id is missing")
    if weather_at is None:
        messages.append("weather_at is missing, invalid, or not an exact hour")
    elif isinstance(source_date, date) and weather_at.date() != source_date:
        messages.append("weather_at does not match source_date")

    for field_name, raw_value, parsed_value in numeric_values:
        if raw_value is not None and parsed_value is None:
            messages.append(f"{field_name} is not numeric")

    if precipitation_mm is not None and precipitation_mm < 0:
        messages.append("precipitation_mm is negative")
    if humidity_pct is not None and not 0 <= humidity_pct <= 100:
        messages.append("humidity_pct is outside 0..100")
    if wind_speed_mps is not None and wind_speed_mps < 0:
        messages.append("wind_speed_mps is negative")
    if snowfall_cm is not None and snowfall_cm < 0:
        messages.append("snowfall_cm is negative")

    if weather_at_raw is None and "weather_at is missing, invalid, or not an exact hour" not in messages:
        messages.append("weather_at is missing, invalid, or not an exact hour")

    return messages
