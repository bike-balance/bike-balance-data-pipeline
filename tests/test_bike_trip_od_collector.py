from __future__ import annotations

import csv
import io
import unittest
import zipfile
from datetime import date
from unittest.mock import patch

import requests

from src.collectors.bike_trip_od_collector import (
    BikeTripOdAuthenticationError,
    BikeTripOdHttpError,
    BikeTripOdInvalidArchiveError,
    BikeTripOdNetworkError,
    BikeTripOdSourceNotPublishedError,
    SOURCE_COLUMNS,
    fetch_bike_trip_od_daily_batch,
)


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int,
        content: bytes,
        content_type: str,
    ) -> None:
        self.status_code = status_code
        self.content = content
        self.headers = {"Content-Type": content_type}


class BikeTripOdCollectorTest(unittest.TestCase):
    target_date = date(2026, 7, 29)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_fetches_normal_zip_response(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            status_code=200,
            content=_build_daily_zip(),
            content_type="application/zip",
        )

        batch = fetch_bike_trip_od_daily_batch(self.target_date)

        self.assertEqual(batch.source_file_date, self.target_date)
        self.assertEqual(len(batch.rows), 1)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_treats_html_response_as_not_published(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            status_code=200,
            content=b"<!DOCTYPE html><html><body>not ready</body></html>",
            content_type="text/html; charset=utf-8",
        )

        with self.assertRaises(BikeTripOdSourceNotPublishedError):
            fetch_bike_trip_od_daily_batch(self.target_date)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_treats_html_not_found_response_as_not_published(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            status_code=404,
            content=b"<!DOCTYPE html><html><body>not found</body></html>",
            content_type="text/html; charset=utf-8",
        )

        with self.assertRaises(BikeTripOdSourceNotPublishedError):
            fetch_bike_trip_od_daily_batch(self.target_date)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_treats_non_html_non_zip_response_as_invalid_archive(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            status_code=200,
            content=b'{"message":"unexpected"}',
            content_type="application/json",
        )

        with self.assertRaises(BikeTripOdInvalidArchiveError):
            fetch_bike_trip_od_daily_batch(self.target_date)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_treats_corrupt_zip_as_invalid_archive(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            status_code=200,
            content=b"PK\x03\x04not-a-real-zip",
            content_type="application/zip",
        )

        with self.assertRaises(BikeTripOdInvalidArchiveError):
            fetch_bike_trip_od_daily_batch(self.target_date)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_treats_network_error_separately(self, mock_get) -> None:
        mock_get.side_effect = requests.ConnectionError("network unavailable")

        with self.assertRaises(BikeTripOdNetworkError):
            fetch_bike_trip_od_daily_batch(self.target_date)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_treats_authentication_error_separately(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            status_code=403,
            content=b"forbidden",
            content_type="text/plain",
        )

        with self.assertRaises(BikeTripOdAuthenticationError):
            fetch_bike_trip_od_daily_batch(self.target_date)

    @patch("src.collectors.bike_trip_od_collector.requests.get")
    def test_treats_server_error_separately(self, mock_get) -> None:
        mock_get.return_value = FakeResponse(
            status_code=503,
            content=b"temporarily unavailable",
            content_type="text/plain",
        )

        with self.assertRaises(BikeTripOdHttpError):
            fetch_bike_trip_od_daily_batch(self.target_date)


def _build_daily_zip() -> bytes:
    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(csv_buffer, fieldnames=sorted(SOURCE_COLUMNS))
    writer.writeheader()
    writer.writerow({column: "test" for column in SOURCE_COLUMNS})

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("bike_trip_od.csv", csv_buffer.getvalue().encode("cp949"))

    return zip_buffer.getvalue()
