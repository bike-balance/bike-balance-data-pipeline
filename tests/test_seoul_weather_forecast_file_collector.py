from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zipfile import ZipFile

from src.collectors.seoul_weather_forecast_file_collector import (
    SeoulWeatherForecastFileError,
    inspect_seoul_weather_forecast_zip,
    iter_seoul_weather_forecast_file_rows,
    validate_required_forecast_categories,
)


class SeoulWeatherForecastFileCollectorTest(unittest.TestCase):
    def test_converts_fileset_utc_times_to_seoul_time(self) -> None:
        with tempfile.TemporaryDirectory() as temp_directory:
            zip_path = _write_zip(
                Path(temp_directory),
                "청운효자동_1시간기온_20260101_20260101.csv",
                ["1,0200,+6,-6.000000", "1,1700,+9,-3.000000"],
            )

            entries = inspect_seoul_weather_forecast_zip(zip_path, 60, 127)
            rows = list(iter_seoul_weather_forecast_file_rows(entries))

        self.assertEqual(entries[0].category, "TMP")
        self.assertEqual(entries[0].start_date, date(2026, 1, 1))
        self.assertEqual(rows[0].forecast_issued_at, datetime(2026, 1, 1, 11))
        self.assertEqual(rows[0].source_row["fcstDate"], "20260101")
        self.assertEqual(rows[0].source_row["fcstTime"], "1700")
        self.assertEqual(rows[1].forecast_issued_at, datetime(2026, 1, 2, 2))
        self.assertEqual(rows[1].source_row["fcstTime"], "1100")

    def test_rejects_grid_that_does_not_match_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_directory:
            zip_path = _write_zip(
                Path(temp_directory),
                "청운효자동_습도_20260101_20260101.csv",
                ["1,0200,+6,60.000000"],
                grid="61_127",
            )

            with self.assertRaises(SeoulWeatherForecastFileError):
                inspect_seoul_weather_forecast_zip(zip_path, 60, 127)

    def test_rejects_duplicate_issue_and_target_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_directory:
            zip_path = _write_zip(
                Path(temp_directory),
                "청운효자동_풍속_20260101_20260101.csv",
                ["1,0200,+6,1.2", "1,0200,+6,1.2"],
            )
            entries = inspect_seoul_weather_forecast_zip(zip_path, 60, 127)

            with self.assertRaises(SeoulWeatherForecastFileError):
                list(iter_seoul_weather_forecast_file_rows(entries))

    def test_skips_monthly_section_start_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_directory:
            zip_path = _write_zip(
                Path(temp_directory),
                "청운효자동_하늘상태_20260101_20260131.csv",
                [
                    "1,0200,+6,1.000000",
                    "Start : 20260102",
                    "2,0200,+6,3.000000",
                ],
            )
            entries = inspect_seoul_weather_forecast_zip(zip_path, 60, 127)

            rows = list(iter_seoul_weather_forecast_file_rows(entries))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1].forecast_issued_at, datetime(2026, 1, 2, 11))

    def test_requires_all_analysis_categories(self) -> None:
        with tempfile.TemporaryDirectory() as temp_directory:
            zip_path = _write_zip(
                Path(temp_directory),
                "청운효자동_1시간기온_20260101_20260101.csv",
                ["1,0200,+6,-6.000000"],
            )
            entries = inspect_seoul_weather_forecast_zip(zip_path, 60, 127)

            with self.assertRaises(SeoulWeatherForecastFileError):
                validate_required_forecast_categories(entries)

    def test_accepts_optional_precipitation_probability_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_directory:
            zip_path = _write_zip(
                Path(temp_directory),
                "청운효자동_강수확률_20260101_20260101.csv",
                ["1,0200,+6,20.000000"],
            )

            entries = inspect_seoul_weather_forecast_zip(zip_path, 60, 127)

        self.assertEqual(entries[0].category, "POP")

    def test_rejects_empty_zip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_directory:
            zip_path = Path(temp_directory) / "empty.zip"
            with ZipFile(zip_path, "w"):
                pass

            with self.assertRaises(SeoulWeatherForecastFileError):
                inspect_seoul_weather_forecast_zip(zip_path, 60, 127)


def _write_zip(
    directory: Path,
    filename: str,
    rows: list[str],
    grid: str = "60_127",
) -> Path:
    zip_path = directory / "forecast.zip"
    content = "\n".join(
        [
            f" format: day,hour,forecast,value  location:{grid} Start : 20260101 ",
            *rows,
            "",
        ]
    )
    with ZipFile(zip_path, "w") as archive:
        archive.writestr(filename, content.encode("cp949"))
    return zip_path


if __name__ == "__main__":
    unittest.main()
