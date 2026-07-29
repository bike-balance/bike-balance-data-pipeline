from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any


DEPARTURE_BASIS = "departure"
ARRIVAL_BASIS = "arrival"
AGGREGATION_TYPE_BY_SOURCE_VALUE = {
    "출발시간": DEPARTURE_BASIS,
    "도착시간": ARRIVAL_BASIS,
}


def transform_bike_trip_od_rows(
    source_rows: Sequence[Mapping[str, Any]],
    source_file_date: date,
    source_file_name: str,
) -> list[dict[str, Any]]:
    return [
        transform_bike_trip_od_row(
            source_row=source_row,
            source_file_date=source_file_date,
            source_file_name=source_file_name,
            source_row_number=row_number,
        )
        for row_number, source_row in enumerate(source_rows, start=1)
    ]


def transform_bike_trip_od_row(
    source_row: Mapping[str, Any],
    source_file_date: date,
    source_file_name: str,
    source_row_number: int,
) -> dict[str, Any]:
    return {
        "source_file_date": source_file_date,
        "source_file_name": source_file_name,
        "source_row_number": source_row_number,
        "source_date_raw": _to_text(source_row.get("기준_날짜")),
        "aggregation_basis_raw": _to_text(source_row.get("집계_기준")),
        "time_slot_raw": _to_text(source_row.get("기준_시간대")),
        "origin_station_id": _to_text(source_row.get("시작_대여소_ID")),
        "origin_station_name": _to_text(source_row.get("시작_대여소명")),
        "destination_station_id": _to_text(source_row.get("종료_대여소_ID")),
        "destination_station_name": _to_text(source_row.get("종료_대여소명")),
        "passenger_count_raw": _to_text(source_row.get("전체_건수")),
        "total_usage_minutes_raw": _to_text(source_row.get("전체_이용_분")),
        "total_usage_distance_raw": _to_text(source_row.get("전체_이용_거리")),
    }


def build_cleaned_bike_trip_od_rows(
    raw_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    return [build_cleaned_bike_trip_od_row(raw_row) for raw_row in raw_rows]


def build_cleaned_bike_trip_od_row(raw_row: Mapping[str, Any]) -> dict[str, Any]:
    source_date = _parse_source_date(raw_row.get("source_date_raw"))
    time_slot = _to_text(raw_row.get("time_slot_raw"))
    demand_at = _parse_demand_at(source_date, time_slot)
    aggregation_type = AGGREGATION_TYPE_BY_SOURCE_VALUE.get(
        _to_text(raw_row.get("aggregation_basis_raw"))
    )
    passenger_count = _to_int(raw_row.get("passenger_count_raw"))
    validation_messages = _build_validation_messages(
        source_date=source_date,
        time_slot=time_slot,
        demand_at=demand_at,
        aggregation_type=aggregation_type,
        origin_station_id=_to_text(raw_row.get("origin_station_id")),
        destination_station_id=_to_text(raw_row.get("destination_station_id")),
        passenger_count=passenger_count,
        passenger_count_raw=_to_text(raw_row.get("passenger_count_raw")),
    )

    return {
        "source_file_date": raw_row["source_file_date"],
        "source_file_name": raw_row["source_file_name"],
        "source_row_number": raw_row["source_row_number"],
        "source_date": source_date,
        "demand_at": demand_at,
        "aggregation_type": aggregation_type,
        "origin_station_id": _to_text(raw_row.get("origin_station_id")),
        "origin_station_name": _to_text(raw_row.get("origin_station_name")),
        "destination_station_id": _to_text(raw_row.get("destination_station_id")),
        "destination_station_name": _to_text(raw_row.get("destination_station_name")),
        "passenger_count": passenger_count,
        "is_valid": not validation_messages,
        "validation_message": "; ".join(validation_messages) or None,
    }


def _build_validation_messages(
    source_date: date | None,
    time_slot: str | None,
    demand_at: datetime | None,
    aggregation_type: str | None,
    origin_station_id: str | None,
    destination_station_id: str | None,
    passenger_count: int | None,
    passenger_count_raw: str | None,
) -> list[str]:
    messages: list[str] = []

    if source_date is None:
        messages.append("source_date is invalid")
    if time_slot is None or not _is_valid_time_slot(time_slot):
        messages.append("time_slot is invalid")
    if demand_at is None:
        messages.append("demand_at is invalid")
    if aggregation_type is None:
        messages.append("aggregation_basis is invalid")
    if not origin_station_id:
        messages.append("origin_station_id is missing")
    if not destination_station_id:
        messages.append("destination_station_id is missing")
    if passenger_count_raw is None or passenger_count is None:
        messages.append("passenger_count is invalid")
    elif passenger_count < 0:
        messages.append("passenger_count is negative")

    return messages


def _parse_source_date(value: Any) -> date | None:
    text = _to_text(value)
    if text is None:
        return None

    for date_format in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, date_format).date()
        except ValueError:
            continue

    return None


def _parse_demand_at(source_date: date | None, time_slot: str | None) -> datetime | None:
    if source_date is None or time_slot is None or not _is_valid_time_slot(time_slot):
        return None

    try:
        return datetime.strptime(
            f"{source_date:%Y%m%d}{time_slot}",
            "%Y%m%d%H%M",
        )
    except ValueError:
        return None


def _is_valid_time_slot(value: str) -> bool:
    if len(value) != 4 or not value.isdigit():
        return False

    hour = int(value[:2])
    minute = int(value[2:])
    return 0 <= hour <= 23 and 0 <= minute <= 59 and minute % 5 == 0


def _to_text(value: Any) -> str | None:
    if value is None:
        return None

    text = str(value).strip()
    return text if text else None


def _to_int(value: Any) -> int | None:
    text = _to_text(value)
    if text is None:
        return None

    try:
        decimal_value = Decimal(text)
    except (InvalidOperation, ValueError):
        return None

    if decimal_value != decimal_value.to_integral_value():
        return None

    return int(decimal_value)
