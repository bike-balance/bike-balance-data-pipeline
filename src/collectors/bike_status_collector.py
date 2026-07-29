from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests


SERVICE_NAME = "bikeList"
RESPONSE_ROOT_KEY = "rentBikeStatus"
SUCCESS_CODE = "INFO-000"
DEFAULT_TIMEOUT_SECONDS = 10
MAX_API_PAGE_SIZE = 1000
DEFAULT_MAX_PAGES = 50


@dataclass(frozen=True)
class BikeStatusPage:
    rows: list[dict[str, Any]]
    total_count: int | None


def fetch_bike_status_rows(
    api_key: str,
    base_url: str,
    start_index: int,
    end_index: int,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    return fetch_bike_status_page(
        api_key=api_key,
        base_url=base_url,
        start_index=start_index,
        end_index=end_index,
        timeout=timeout,
    ).rows


def fetch_bike_status_page(
    api_key: str,
    base_url: str,
    start_index: int,
    end_index: int,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> BikeStatusPage:
    url = build_bike_status_url(api_key, base_url, start_index, end_index)

    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        response_body = response.json()
    except requests.Timeout as exc:
        raise RuntimeError("Seoul bike API request timed out.") from exc
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else "unknown"
        raise RuntimeError(
            f"Seoul bike API HTTP error. status={status_code}"
        ) from exc
    except requests.RequestException as exc:
        raise RuntimeError(f"Seoul bike API network error. {exc}") from exc
    except ValueError as exc:
        raise RuntimeError("Seoul bike API did not return valid JSON.") from exc

    return extract_bike_status_page(response_body)


def fetch_all_bike_status_rows(
    api_key: str,
    base_url: str,
    start_index: int = 1,
    page_size: int = MAX_API_PAGE_SIZE,
    max_pages: int = DEFAULT_MAX_PAGES,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    _validate_pagination_options(start_index, page_size, max_pages)

    all_rows: list[dict[str, Any]] = []
    current_start_index = start_index
    total_count: int | None = None

    for _ in range(max_pages):
        current_end_index = current_start_index + page_size - 1
        page = fetch_bike_status_page(
            api_key=api_key,
            base_url=base_url,
            start_index=current_start_index,
            end_index=current_end_index,
            timeout=timeout,
        )
        all_rows.extend(page.rows)

        if total_count is None and page.total_count is not None:
            total_count = page.total_count

        if not page.rows:
            return _deduplicate_station_rows(all_rows)

        if len(page.rows) < page_size:
            return _deduplicate_station_rows(all_rows)

        if total_count is not None and total_count > page_size:
            if current_end_index >= total_count:
                return _deduplicate_station_rows(all_rows)

        next_start_index = current_end_index + 1
        if next_start_index <= current_start_index:
            raise RuntimeError("Bike status pagination did not advance to the next page.")

        current_start_index = next_start_index

    raise RuntimeError(
        "Bike status pagination reached COLLECT_MAX_PAGES before completion. "
        "Increase COLLECT_MAX_PAGES after confirming the API response."
    )


def build_bike_status_url(
    api_key: str,
    base_url: str,
    start_index: int,
    end_index: int,
) -> str:
    if not api_key or api_key == "change_me":
        raise ValueError("SEOUL_BIKE_API_KEY must be configured in .env.")
    if start_index < 1:
        raise ValueError("COLLECT_START_INDEX must be at least 1.")
    if end_index < start_index:
        raise ValueError("The bike status end index must not be smaller than start index.")

    clean_base_url = base_url.rstrip("/")
    return f"{clean_base_url}/{api_key}/json/{SERVICE_NAME}/{start_index}/{end_index}"


def extract_bike_status_page(response_body: dict[str, Any]) -> BikeStatusPage:
    response_root = _get_response_root(response_body)
    rows = _extract_rows(response_root)
    total_count = _extract_total_count(response_root)
    return BikeStatusPage(rows=rows, total_count=total_count)


def extract_bike_status_rows(response_body: dict[str, Any]) -> list[dict[str, Any]]:
    return extract_bike_status_page(response_body).rows


def _get_response_root(response_body: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(response_body, dict):
        raise RuntimeError("Seoul bike API response must be a JSON object.")

    response_root = response_body.get(RESPONSE_ROOT_KEY)
    if not isinstance(response_root, dict):
        result = response_body.get("RESULT", {})
        code = result.get("CODE", "unknown") if isinstance(result, dict) else "unknown"
        message = (
            result.get("MESSAGE", "Unknown API error")
            if isinstance(result, dict)
            else "Unknown API error"
        )
        raise RuntimeError(f"Seoul bike API response error: {code} - {message}")

    result = response_root.get("RESULT", {})
    code = result.get("CODE") if isinstance(result, dict) else None
    if code and code != SUCCESS_CODE:
        message = result.get("MESSAGE", "Unknown API error")
        raise RuntimeError(f"Seoul bike API response error: {code} - {message}")

    return response_root


def _extract_rows(response_root: dict[str, Any]) -> list[dict[str, Any]]:
    rows = response_root.get("row", [])
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise RuntimeError("Seoul bike API row value must be a list.")
    if not all(isinstance(row, dict) for row in rows):
        raise RuntimeError("Seoul bike API rows must be JSON objects.")

    return rows


def _extract_total_count(response_root: dict[str, Any]) -> int | None:
    value = response_root.get("list_total_count")
    if value is None or str(value).strip() == "":
        return None

    try:
        total_count = int(str(value).replace(",", "").strip())
    except (TypeError, ValueError) as exc:
        raise RuntimeError("Seoul bike API list_total_count is not an integer.") from exc

    if total_count < 0:
        raise RuntimeError("Seoul bike API list_total_count cannot be negative.")

    return total_count


def _validate_pagination_options(
    start_index: int,
    page_size: int,
    max_pages: int,
) -> None:
    if start_index < 1:
        raise ValueError("COLLECT_START_INDEX must be at least 1.")
    if page_size < 1 or page_size > MAX_API_PAGE_SIZE:
        raise ValueError(
            f"COLLECT_PAGE_SIZE must be between 1 and {MAX_API_PAGE_SIZE}."
        )
    if max_pages < 1:
        raise ValueError("COLLECT_MAX_PAGES must be at least 1.")


def _deduplicate_station_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique_rows: list[dict[str, Any]] = []
    station_ids: set[str] = set()

    for row in rows:
        station_id = str(row.get("stationId", "")).strip()
        if station_id and station_id in station_ids:
            continue
        if station_id:
            station_ids.add(station_id)
        unique_rows.append(row)

    return unique_rows
