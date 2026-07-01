from __future__ import annotations

from typing import Any

import requests


SERVICE_NAME = "bikeList"
RESPONSE_ROOT_KEY = "rentBikeStatus"
SUCCESS_CODE = "INFO-000"
DEFAULT_TIMEOUT_SECONDS = 10


def fetch_bike_status_rows(
    api_key: str,
    base_url: str,
    start_index: int,
    end_index: int,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    url = build_bike_status_url(api_key, base_url, start_index, end_index)

    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        response_body = response.json()
    except requests.Timeout as exc:
        raise RuntimeError("서울시 API 요청 시간이 초과되었습니다.") from exc
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else "unknown"
        raise RuntimeError(f"서울시 API HTTP 오류가 발생했습니다. status={status_code}") from exc
    except requests.RequestException as exc:
        raise RuntimeError(f"서울시 API 네트워크 오류가 발생했습니다. {exc}") from exc
    except ValueError as exc:
        raise RuntimeError("서울시 API 응답을 JSON으로 해석하지 못했습니다.") from exc

    return extract_bike_status_rows(response_body)


def build_bike_status_url(
    api_key: str,
    base_url: str,
    start_index: int,
    end_index: int,
) -> str:
    if not api_key or api_key == "change_me":
        raise ValueError("SEOUL_BIKE_API_KEY를 .env에 설정해야 합니다.")
    if start_index < 1:
        raise ValueError("COLLECT_START_INDEX는 1 이상이어야 합니다.")
    if end_index < start_index:
        raise ValueError("COLLECT_END_INDEX는 COLLECT_START_INDEX보다 크거나 같아야 합니다.")

    clean_base_url = base_url.rstrip("/")
    return f"{clean_base_url}/{api_key}/json/{SERVICE_NAME}/{start_index}/{end_index}"


def extract_bike_status_rows(response_body: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(response_body, dict):
        raise RuntimeError("서울시 API 응답 형식이 올바르지 않습니다.")

    response_root = response_body.get(RESPONSE_ROOT_KEY)
    if not isinstance(response_root, dict):
        result = response_body.get("RESULT", {})
        code = result.get("CODE", "unknown") if isinstance(result, dict) else "unknown"
        message = result.get("MESSAGE", "알 수 없는 오류") if isinstance(result, dict) else "알 수 없는 오류"
        raise RuntimeError(f"서울시 API 응답 오류: {code} - {message}")

    result = response_root.get("RESULT", {})
    code = result.get("CODE") if isinstance(result, dict) else None
    if code and code != SUCCESS_CODE:
        message = result.get("MESSAGE", "알 수 없는 오류")
        raise RuntimeError(f"서울시 API 응답 오류: {code} - {message}")

    rows = response_root.get("row", [])
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise RuntimeError("서울시 API row 값이 list 형식이 아닙니다.")

    return rows
