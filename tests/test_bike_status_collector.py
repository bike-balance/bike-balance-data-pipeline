from __future__ import annotations

import traceback
import unittest
from unittest.mock import patch

import requests

from src.collectors.bike_status_collector import fetch_bike_status_page


class BikeStatusCollectorSecurityTest(unittest.TestCase):
    @patch("src.collectors.bike_status_collector.requests.get")
    def test_network_error_does_not_expose_api_key(
        self,
        requests_get_mock,
    ) -> None:
        api_key = "test-secret-api-key"
        requests_get_mock.side_effect = requests.ConnectionError(
            f"Failed to connect to https://example.test/{api_key}/json/bikeList"
        )

        with self.assertRaises(RuntimeError) as raised:
            fetch_bike_status_page(
                api_key=api_key,
                base_url="https://example.test",
                start_index=1,
                end_index=1000,
            )

        self.assertEqual(
            str(raised.exception),
            "Seoul bike API network error.",
        )
        self.assertNotIn(api_key, str(raised.exception))
        formatted_traceback = "".join(
            traceback.format_exception(raised.exception)
        )
        self.assertNotIn(api_key, formatted_traceback)


if __name__ == "__main__":
    unittest.main()
