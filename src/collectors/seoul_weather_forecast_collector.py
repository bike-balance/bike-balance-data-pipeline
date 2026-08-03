from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

import requests


DEFAULT_TIMEOUT_SECONDS = 60
PAGE_SIZE = 1000
SUCCESS_RESULT_CODE = "00"
AUTH_ERROR_CODES = {"20", "21", "30", "31", "32"}
NO_DATA_RESULT_CODES = {"03"}
FORECAST_ISSUE_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)


class SeoulWeatherForecastCollectorError(RuntimeError):
    pass


class SeoulWeatherForecastAuthenticationError(SeoulWeatherForecastCollectorError):
    pass


class SeoulWeatherForecastHttpError(SeoulWeatherForecastCollectorError):
    pass


class SeoulWeatherForecastNetworkError(SeoulWeatherForecastCollectorError):
    pass


class SeoulWeatherForecastApiError(SeoulWeatherForecastCollectorError):
    pass


class SeoulWeatherForecastDataUnavailableError(
    SeoulWeatherForecastCollectorError
):
    pass


def fetch_seoul_weather_forecast_rows(
    api_key: str,
    base_url: str,
    grid_x: int,
    grid_y: int,
    forecast_issued_at: datetime,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    if not api_key.strip():
        raise SeoulWeatherForecastAuthenticationError(
            "KMA_FORECAST_API_KEY must be configured in .env."
        )

    issued_at = _normalize_issue_time(forecast_issued_at)
    rows: list[dict[str, Any]] = []
    page_number = 1
    total_count: int | None = None

    while total_count is None or len(rows) < total_count:
        page_rows, total_count = _fetch_forecast_page(
            api_key=api_key,
            base_url=base_url,
            grid_x=grid_x,
            grid_y=grid_y,
            forecast_issued_at=issued_at,
            page_number=page_number,
            timeout=timeout,
        )
        if not page_rows and len(rows) < total_count:
            raise SeoulWeatherForecastApiError(
                "KMA forecast pagination stopped before all rows were returned. "
                f"issued_at={issued_at.isoformat()}, page={page_number}"
            )

        rows.extend(page_rows)
        page_number += 1

    if not rows:
        raise SeoulWeatherForecastDataUnavailableError(
            "KMA short-range forecast is not available. "
            f"issued_at={issued_at.isoformat()}, grid={grid_x},{grid_y}"
        )

    _validate_source_rows(rows, issued_at, grid_x, grid_y)
    return rows


def _fetch_forecast_page(
    api_key: str,
    base_url: str,
    grid_x: int,
    grid_y: int,
    forecast_issued_at: datetime,
    page_number: int,
    timeout: int,
) -> tuple[list[dict[str, Any]], int]:
    try:
        response = requests.get(
            base_url,
            params={
                "authKey": api_key,
                "pageNo": page_number,
                "numOfRows": PAGE_SIZE,
                "dataType": "JSON",
                "base_date": forecast_issued_at.strftime("%Y%m%d"),
                "base_time": forecast_issued_at.strftime("%H%M"),
                "nx": grid_x,
                "ny": grid_y,
            },
            timeout=timeout,
        )
    except requests.Timeout as exc:
        raise SeoulWeatherForecastNetworkError(
            "KMA forecast request timed out. "
            f"issued_at={forecast_issued_at.isoformat()}"
        ) from exc
    except requests.RequestException as exc:
        raise SeoulWeatherForecastNetworkError(
            "KMA forecast network error. "
            f"issued_at={forecast_issued_at.isoformat()}"
        ) from exc

    if response.status_code in {401, 403}:
        raise SeoulWeatherForecastAuthenticationError(
            "KMA forecast request was rejected. "
            f"issued_at={forecast_issued_at.isoformat()}, "
            f"status={response.status_code}"
        )
    if response.status_code >= 400:
        raise SeoulWeatherForecastHttpError(
            "KMA forecast HTTP request failed. "
            f"issued_at={forecast_issued_at.isoformat()}, "
            f"status={response.status_code}"
        )

    try:
        payload = response.json()
    except requests.JSONDecodeError as exc:
        content_type = response.headers.get("Content-Type", "missing")
        raise SeoulWeatherForecastApiError(
            "KMA forecast returned a non-JSON response. "
            f"issued_at={forecast_issued_at.isoformat()}, "
            f"content_type={content_type}"
        ) from exc

    return _parse_forecast_page(payload, forecast_issued_at)


def _parse_forecast_page(
    payload: Any,
    forecast_issued_at: datetime,
) -> tuple[list[dict[str, Any]], int]:
    if not isinstance(payload, Mapping):
        raise SeoulWeatherForecastApiError(
            "KMA forecast response root must be a JSON object."
        )

    response_data = payload.get("response")
    if not isinstance(response_data, Mapping):
        raise SeoulWeatherForecastApiError("KMA forecast response object is missing.")

    header = response_data.get("header")
    if not isinstance(header, Mapping):
        raise SeoulWeatherForecastApiError("KMA forecast response header is missing.")

    result_code = str(header.get("resultCode", ""))
    if result_code in AUTH_ERROR_CODES:
        raise SeoulWeatherForecastAuthenticationError(
            f"KMA forecast authentication failed. result_code={result_code}"
        )
    if result_code in NO_DATA_RESULT_CODES:
        raise SeoulWeatherForecastDataUnavailableError(
            "KMA short-range forecast is not available. "
            f"issued_at={forecast_issued_at.isoformat()}"
        )
    if result_code != SUCCESS_RESULT_CODE:
        raise SeoulWeatherForecastApiError(
            "KMA forecast API returned an error. "
            f"result_code={result_code or 'missing'}"
        )

    body = response_data.get("body")
    if not isinstance(body, Mapping):
        raise SeoulWeatherForecastApiError("KMA forecast response body is missing.")

    total_count = _to_non_negative_int(body.get("totalCount"), "totalCount")
    items = body.get("items")
    if items in (None, ""):
        return [], total_count
    if not isinstance(items, Mapping):
        raise SeoulWeatherForecastApiError(
            "KMA forecast response items have an invalid format."
        )

    item_data = items.get("item", [])
    if isinstance(item_data, Mapping):
        return [dict(item_data)], total_count
    if not isinstance(item_data, list) or not all(
        isinstance(item, Mapping) for item in item_data
    ):
        raise SeoulWeatherForecastApiError(
            "KMA forecast response item list has an invalid format."
        )

    return [dict(item) for item in item_data], total_count


def _validate_source_rows(
    rows: list[dict[str, Any]],
    forecast_issued_at: datetime,
    grid_x: int,
    grid_y: int,
) -> None:
    expected_date = forecast_issued_at.strftime("%Y%m%d")
    expected_time = forecast_issued_at.strftime("%H%M")
    observed_keys: set[tuple[str, ...]] = set()

    for row in rows:
        base_date = _to_text(row.get("baseDate"))
        base_time = _to_text(row.get("baseTime"))
        row_grid_x = _to_int(row.get("nx"))
        row_grid_y = _to_int(row.get("ny"))

        if base_date != expected_date or base_time != expected_time:
            raise SeoulWeatherForecastApiError(
                "KMA forecast returned an unexpected issue time. "
                f"expected={forecast_issued_at.isoformat()}"
            )
        if row_grid_x != grid_x or row_grid_y != grid_y:
            raise SeoulWeatherForecastApiError(
                "KMA forecast returned an unexpected grid. "
                f"expected={grid_x},{grid_y}"
            )

        source_key = (
            base_date,
            base_time,
            _to_text(row.get("fcstDate")),
            _to_text(row.get("fcstTime")),
            _to_text(row.get("category")),
            str(row_grid_x),
            str(row_grid_y),
        )
        if source_key in observed_keys:
            raise SeoulWeatherForecastApiError(
                "KMA forecast returned a duplicate category snapshot. "
                f"issued_at={forecast_issued_at.isoformat()}"
            )
        observed_keys.add(source_key)


def _normalize_issue_time(value: datetime) -> datetime:
    normalized_value = value.replace(tzinfo=None)
    if (
        normalized_value.hour not in FORECAST_ISSUE_HOURS
        or normalized_value.minute != 0
        or normalized_value.second != 0
        or normalized_value.microsecond != 0
    ):
        raise ValueError(
            "forecast_issued_at must be an official KMA issue time: "
            "02, 05, 08, 11, 14, 17, 20, or 23 KST."
        )
    return normalized_value


def _to_non_negative_int(value: Any, field_name: str) -> int:
    try:
        parsed_value = int(value)
    except (TypeError, ValueError) as exc:
        raise SeoulWeatherForecastApiError(
            f"KMA forecast {field_name} must be an integer."
        ) from exc

    if parsed_value < 0:
        raise SeoulWeatherForecastApiError(
            f"KMA forecast {field_name} must not be negative."
        )
    return parsed_value


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()
