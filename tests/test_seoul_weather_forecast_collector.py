from __future__ import annotations

import traceback
import unittest
from datetime import datetime
from unittest.mock import patch

import requests

from src.collectors.seoul_weather_forecast_collector import (
    SeoulWeatherForecastApiError,
    SeoulWeatherForecastAuthenticationError,
    SeoulWeatherForecastDataUnavailableError,
    SeoulWeatherForecastNetworkError,
    fetch_seoul_weather_forecast_rows,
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


class SeoulWeatherForecastCollectorTest(unittest.TestCase):
    issued_at = datetime(2026, 8, 3, 8)

    @patch("src.collectors.seoul_weather_forecast_collector.requests.get")
    def test_fetches_paginated_forecast_rows(self, mock_get) -> None:
        first_item = _forecast_item(category="TMP", value="28")
        second_item = _forecast_item(category="REH", value="70")
        mock_get.side_effect = [
            FakeResponse(payload=_success_payload([first_item], total_count=2)),
            FakeResponse(payload=_success_payload([second_item], total_count=2)),
        ]

        rows = self._fetch()

        self.assertEqual(rows, [first_item, second_item])
        first_params = mock_get.call_args_list[0].kwargs["params"]
        self.assertEqual(first_params["authKey"], "test-key")
        self.assertEqual(first_params["base_date"], "20260803")
        self.assertEqual(first_params["base_time"], "0800")
        self.assertEqual(first_params["nx"], 60)
        self.assertEqual(first_params["ny"], 127)

    def test_requires_api_key(self) -> None:
        with self.assertRaises(SeoulWeatherForecastAuthenticationError):
            fetch_seoul_weather_forecast_rows(
                api_key="",
                base_url="https://example.test/forecast",
                grid_x=60,
                grid_y=127,
                forecast_issued_at=self.issued_at,
            )

    def test_rejects_non_official_issue_time(self) -> None:
        with self.assertRaises(ValueError):
            fetch_seoul_weather_forecast_rows(
                api_key="test-key",
                base_url="https://example.test/forecast",
                grid_x=60,
                grid_y=127,
                forecast_issued_at=datetime(2026, 8, 3, 9),
            )

    @patch("src.collectors.seoul_weather_forecast_collector.requests.get")
    def test_separates_authentication_error(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            payload={
                "response": {
                    "header": {"resultCode": "30"},
                    "body": {},
                }
            }
        )

        with self.assertRaises(SeoulWeatherForecastAuthenticationError):
            self._fetch()

    @patch("src.collectors.seoul_weather_forecast_collector.requests.get")
    def test_separates_unavailable_forecast(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            payload={
                "response": {
                    "header": {"resultCode": "03"},
                    "body": {},
                }
            }
        )

        with self.assertRaises(SeoulWeatherForecastDataUnavailableError):
            self._fetch()

    @patch("src.collectors.seoul_weather_forecast_collector.requests.get")
    def test_rejects_non_json_without_exposing_key(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            json_error=requests.JSONDecodeError("invalid", "", 0),
            content_type="text/html",
        )

        with self.assertRaises(SeoulWeatherForecastApiError) as raised_error:
            self._fetch()

        self.assertNotIn("test-key", str(raised_error.exception))

    @patch("src.collectors.seoul_weather_forecast_collector.requests.get")
    def test_separates_network_error(self, mock_get) -> None:
        api_key = "test-secret-forecast-key"
        mock_get.side_effect = requests.ConnectionError(
            f"network unavailable: https://example.test?authKey={api_key}"
        )

        with self.assertRaises(
            SeoulWeatherForecastNetworkError
        ) as raised_error:
            fetch_seoul_weather_forecast_rows(
                api_key=api_key,
                base_url="https://example.test/forecast",
                grid_x=60,
                grid_y=127,
                forecast_issued_at=self.issued_at,
            )

        formatted_traceback = "".join(
            traceback.format_exception(raised_error.exception)
        )
        self.assertNotIn(api_key, formatted_traceback)

    @patch("src.collectors.seoul_weather_forecast_collector.requests.get")
    def test_rejects_duplicate_category_snapshot(self, mock_get) -> None:
        item = _forecast_item()
        mock_get.return_value = FakeResponse(
            payload=_success_payload([item, dict(item)])
        )

        with self.assertRaises(SeoulWeatherForecastApiError):
            self._fetch()

    @patch("src.collectors.seoul_weather_forecast_collector.requests.get")
    def test_rejects_unexpected_grid(self, mock_get) -> None:
        item = _forecast_item()
        item["nx"] = 59
        mock_get.return_value = FakeResponse(payload=_success_payload([item]))

        with self.assertRaises(SeoulWeatherForecastApiError):
            self._fetch()

    def _fetch(self):
        return fetch_seoul_weather_forecast_rows(
            api_key="test-key",
            base_url="https://example.test/forecast",
            grid_x=60,
            grid_y=127,
            forecast_issued_at=self.issued_at,
        )


def _success_payload(
    items: list[dict[str, object]],
    total_count: int | None = None,
) -> dict:
    return {
        "response": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
            "body": {
                "totalCount": len(items) if total_count is None else total_count,
                "items": {"item": items},
            },
        }
    }


def _forecast_item(
    category: str = "TMP",
    value: str = "28",
) -> dict[str, object]:
    return {
        "baseDate": "20260803",
        "baseTime": "0800",
        "fcstDate": "20260803",
        "fcstTime": "0900",
        "category": category,
        "fcstValue": value,
        "nx": 60,
        "ny": 127,
    }


if __name__ == "__main__":
    unittest.main()
