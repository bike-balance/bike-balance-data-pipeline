from __future__ import annotations

import traceback
import unittest
from datetime import date
from unittest.mock import patch

import requests

from src.collectors.seoul_weather_collector import (
    SeoulWeatherApiError,
    SeoulWeatherAuthenticationError,
    SeoulWeatherDataUnavailableError,
    SeoulWeatherNetworkError,
    fetch_seoul_weather_rows,
)


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        payload=None,
        json_error: Exception | None = None,
        content_type: str = "application/json",
    ) -> None:
        self.status_code = status_code
        self.payload = payload
        self.json_error = json_error
        self.headers = {"Content-Type": content_type}

    def json(self):
        if self.json_error is not None:
            raise self.json_error
        return self.payload


class SeoulWeatherCollectorTest(unittest.TestCase):
    target_date = date(2026, 8, 1)

    @patch("src.collectors.seoul_weather_collector.requests.get")
    def test_fetches_normal_hourly_response(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(payload=_success_payload([_weather_item()]))

        rows = fetch_seoul_weather_rows(
            api_key="test-key",
            base_url="https://example.test/weather",
            station_id="108",
            target_date=self.target_date,
        )

        self.assertEqual(rows, [_weather_item()])
        request_params = mock_get.call_args.kwargs["params"]
        self.assertEqual(request_params["startHh"], "00")
        self.assertEqual(request_params["endHh"], "23")
        self.assertEqual(request_params["stnIds"], "108")

    def test_requires_api_key(self) -> None:
        with self.assertRaises(SeoulWeatherAuthenticationError):
            fetch_seoul_weather_rows(
                api_key="",
                base_url="https://example.test/weather",
                station_id="108",
                target_date=self.target_date,
            )

    @patch("src.collectors.seoul_weather_collector.requests.get")
    def test_separates_authentication_api_error(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            payload={
                "response": {
                    "header": {"resultCode": "30"},
                    "body": {},
                }
            }
        )

        with self.assertRaises(SeoulWeatherAuthenticationError):
            self._fetch()

    @patch("src.collectors.seoul_weather_collector.requests.get")
    def test_separates_unavailable_data(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            payload={
                "response": {
                    "header": {"resultCode": "03"},
                    "body": {},
                }
            }
        )

        with self.assertRaises(SeoulWeatherDataUnavailableError):
            self._fetch()

    @patch("src.collectors.seoul_weather_collector.requests.get")
    def test_rejects_non_json_response_without_logging_body(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            json_error=requests.JSONDecodeError("invalid", "", 0),
            content_type="text/html",
        )

        with self.assertRaises(SeoulWeatherApiError) as raised_error:
            self._fetch()

        self.assertNotIn("test-key", str(raised_error.exception))

    @patch("src.collectors.seoul_weather_collector.requests.get")
    def test_separates_network_error(self, mock_get) -> None:
        api_key = "test-secret-weather-key"
        mock_get.side_effect = requests.ConnectionError(
            f"network unavailable: https://example.test?ServiceKey={api_key}"
        )

        with self.assertRaises(SeoulWeatherNetworkError) as raised_error:
            fetch_seoul_weather_rows(
                api_key=api_key,
                base_url="https://example.test/weather",
                station_id="108",
                target_date=self.target_date,
            )

        formatted_traceback = "".join(
            traceback.format_exception(raised_error.exception)
        )
        self.assertNotIn(api_key, formatted_traceback)

    @patch("src.collectors.seoul_weather_collector.requests.get")
    def test_rejects_duplicate_station_hour(self, mock_get) -> None:
        item = _weather_item()
        mock_get.return_value = FakeResponse(
            payload=_success_payload([item, dict(item)])
        )

        with self.assertRaises(SeoulWeatherApiError):
            self._fetch()

    def _fetch(self):
        return fetch_seoul_weather_rows(
            api_key="test-key",
            base_url="https://example.test/weather",
            station_id="108",
            target_date=self.target_date,
        )


def _success_payload(items: list[dict[str, str]]) -> dict:
    return {
        "response": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
            "body": {
                "totalCount": len(items),
                "items": {"item": items},
            },
        }
    }


def _weather_item() -> dict[str, str]:
    return {
        "tm": "2026-08-01 00:00",
        "stnId": "108",
        "stnNm": "Seoul",
        "ta": "25.1",
        "rn": "",
        "hm": "70",
        "ws": "1.2",
        "hr3Fhsc": "",
        "dmstMtphNo": "",
    }
