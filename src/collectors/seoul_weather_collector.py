from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import requests


DEFAULT_TIMEOUT_SECONDS = 60
PAGE_SIZE = 100
SUCCESS_RESULT_CODE = "00"
AUTH_ERROR_CODES = {"20", "21", "30", "31", "32"}
NO_DATA_RESULT_CODES = {"03"}


class SeoulWeatherCollectorError(RuntimeError):
    pass


class SeoulWeatherAuthenticationError(SeoulWeatherCollectorError):
    pass


class SeoulWeatherHttpError(SeoulWeatherCollectorError):
    pass


class SeoulWeatherNetworkError(SeoulWeatherCollectorError):
    pass


class SeoulWeatherApiError(SeoulWeatherCollectorError):
    pass


class SeoulWeatherDataUnavailableError(SeoulWeatherCollectorError):
    pass


def fetch_seoul_weather_rows(
    api_key: str,
    base_url: str,
    station_id: str,
    target_date: date,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    if not api_key.strip():
        raise SeoulWeatherAuthenticationError(
            "KMA_ASOS_API_KEY must be configured in .env."
        )

    rows: list[dict[str, Any]] = []
    page_number = 1
    total_count: int | None = None

    while total_count is None or len(rows) < total_count:
        page_rows, total_count = _fetch_weather_page(
            api_key=api_key,
            base_url=base_url,
            station_id=station_id,
            target_date=target_date,
            page_number=page_number,
            timeout=timeout,
        )
        if not page_rows and len(rows) < total_count:
            raise SeoulWeatherApiError(
                "KMA ASOS pagination stopped before all rows were returned. "
                f"target={target_date.isoformat()}, page={page_number}"
            )

        rows.extend(page_rows)
        page_number += 1

    if not rows:
        raise SeoulWeatherDataUnavailableError(
            "KMA ASOS hourly observations are not available. "
            f"target={target_date.isoformat()}, station={station_id}"
        )

    _validate_source_rows(rows, station_id, target_date)
    return rows


def _fetch_weather_page(
    api_key: str,
    base_url: str,
    station_id: str,
    target_date: date,
    page_number: int,
    timeout: int,
) -> tuple[list[dict[str, Any]], int]:
    try:
        response = requests.get(
            base_url,
            params={
                "ServiceKey": api_key,
                "pageNo": page_number,
                "numOfRows": PAGE_SIZE,
                "dataType": "JSON",
                "dataCd": "ASOS",
                "dateCd": "HR",
                "startDt": target_date.strftime("%Y%m%d"),
                "startHh": "00",
                "endDt": target_date.strftime("%Y%m%d"),
                "endHh": "23",
                "stnIds": station_id,
            },
            timeout=timeout,
        )
    except requests.Timeout as exc:
        raise SeoulWeatherNetworkError(
            f"KMA ASOS request timed out. target={target_date.isoformat()}"
        ) from exc
    except requests.RequestException as exc:
        raise SeoulWeatherNetworkError(
            f"KMA ASOS network error. target={target_date.isoformat()}"
        ) from exc

    if response.status_code in {401, 403}:
        raise SeoulWeatherAuthenticationError(
            "KMA ASOS request was rejected. "
            f"target={target_date.isoformat()}, status={response.status_code}"
        )
    if response.status_code >= 400:
        raise SeoulWeatherHttpError(
            "KMA ASOS HTTP request failed. "
            f"target={target_date.isoformat()}, status={response.status_code}"
        )

    try:
        payload = response.json()
    except requests.JSONDecodeError as exc:
        content_type = response.headers.get("Content-Type", "missing")
        raise SeoulWeatherApiError(
            "KMA ASOS returned a non-JSON response. "
            f"target={target_date.isoformat()}, content_type={content_type}"
        ) from exc

    return _parse_weather_page(payload, target_date)


def _parse_weather_page(
    payload: Any,
    target_date: date,
) -> tuple[list[dict[str, Any]], int]:
    if not isinstance(payload, Mapping):
        raise SeoulWeatherApiError("KMA ASOS response root must be a JSON object.")

    response_data = payload.get("response")
    if not isinstance(response_data, Mapping):
        raise SeoulWeatherApiError("KMA ASOS response object is missing.")

    header = response_data.get("header")
    if not isinstance(header, Mapping):
        raise SeoulWeatherApiError("KMA ASOS response header is missing.")

    result_code = str(header.get("resultCode", ""))
    if result_code in AUTH_ERROR_CODES:
        raise SeoulWeatherAuthenticationError(
            f"KMA ASOS authentication failed. result_code={result_code}"
        )
    if result_code in NO_DATA_RESULT_CODES:
        raise SeoulWeatherDataUnavailableError(
            "KMA ASOS hourly observations are not available. "
            f"target={target_date.isoformat()}"
        )
    if result_code != SUCCESS_RESULT_CODE:
        raise SeoulWeatherApiError(
            f"KMA ASOS API returned an error. result_code={result_code or 'missing'}"
        )

    body = response_data.get("body")
    if not isinstance(body, Mapping):
        raise SeoulWeatherApiError("KMA ASOS response body is missing.")

    total_count = _to_non_negative_int(body.get("totalCount"), "totalCount")
    items = body.get("items")
    if items in (None, ""):
        return [], total_count
    if not isinstance(items, Mapping):
        raise SeoulWeatherApiError("KMA ASOS response items have an invalid format.")

    item_data = items.get("item", [])
    if isinstance(item_data, Mapping):
        return [dict(item_data)], total_count
    if not isinstance(item_data, list) or not all(
        isinstance(item, Mapping) for item in item_data
    ):
        raise SeoulWeatherApiError("KMA ASOS response item list has an invalid format.")

    return [dict(item) for item in item_data], total_count


def _validate_source_rows(
    rows: list[dict[str, Any]],
    station_id: str,
    target_date: date,
) -> None:
    observed_keys: set[tuple[str, str]] = set()

    for row in rows:
        row_station_id = str(row.get("stnId", "")).strip()
        weather_at = str(row.get("tm", "")).strip()
        if row_station_id and row_station_id != station_id:
            raise SeoulWeatherApiError(
                "KMA ASOS returned an unexpected station. "
                f"target={target_date.isoformat()}, station={row_station_id}"
            )

        observation_key = (row_station_id, weather_at)
        if observation_key in observed_keys:
            raise SeoulWeatherApiError(
                "KMA ASOS returned a duplicate station-hour observation. "
                f"target={target_date.isoformat()}"
            )
        observed_keys.add(observation_key)


def _to_non_negative_int(value: Any, field_name: str) -> int:
    try:
        parsed_value = int(value)
    except (TypeError, ValueError) as exc:
        raise SeoulWeatherApiError(
            f"KMA ASOS {field_name} must be an integer."
        ) from exc

    if parsed_value < 0:
        raise SeoulWeatherApiError(
            f"KMA ASOS {field_name} must not be negative."
        )
    return parsed_value
