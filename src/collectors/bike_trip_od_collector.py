from __future__ import annotations

import csv
import io
import zipfile
from datetime import date
from typing import Any

import requests


TRIP_OD_DATASET_ID = "OA-21229"
TRIP_OD_DOWNLOAD_URL = "https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do"
DEFAULT_TIMEOUT_SECONDS = 60
SOURCE_COLUMNS = {
    "기준_날짜",
    "집계_기준",
    "기준_시간대",
    "시작_대여소_ID",
    "시작_대여소명",
    "종료_대여소_ID",
    "종료_대여소명",
    "전체_건수",
    "전체_이용_분",
    "전체_이용_거리",
}


def fetch_bike_trip_od_rows(
    target_date: date,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, str | None]]:
    try:
        response = requests.get(
            TRIP_OD_DOWNLOAD_URL,
            params={
                "useCache": "false",
                "infId": TRIP_OD_DATASET_ID,
                "seqNo": "",
                "seq": target_date.strftime("%y%m%d"),
                "infSeq": "1",
            },
            timeout=timeout,
        )
        response.raise_for_status()
    except requests.Timeout as exc:
        raise RuntimeError(
            f"Bike trip OD download timed out. target_date={target_date.isoformat()}"
        ) from exc
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else "unknown"
        raise RuntimeError(
            "Bike trip OD download failed. "
            f"target_date={target_date.isoformat()}, status={status_code}"
        ) from exc
    except requests.RequestException as exc:
        raise RuntimeError(f"Bike trip OD network error. {exc}") from exc

    return extract_bike_trip_od_rows(response.content)


def build_bike_trip_od_source_file_name(target_date: date) -> str:
    return f"tpss_bcycl_od_statnhm_{target_date:%Y%m%d}.zip"


def extract_bike_trip_od_rows(content: bytes) -> list[dict[str, str | None]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise RuntimeError(
            "Bike trip OD source did not return a valid ZIP file. "
            "The target date may not be published yet."
        ) from exc

    with archive:
        csv_entries = [
            entry
            for entry in archive.infolist()
            if not entry.is_dir() and entry.filename.lower().endswith(".csv")
        ]
        if len(csv_entries) != 1:
            raise RuntimeError(
                "Bike trip OD ZIP must contain exactly one CSV file. "
                f"found={len(csv_entries)}"
            )

        return _read_csv_rows(archive, csv_entries[0])


def _read_csv_rows(
    archive: zipfile.ZipFile,
    entry: zipfile.ZipInfo,
) -> list[dict[str, str | None]]:
    last_error: UnicodeDecodeError | None = None

    for encoding in ("cp949", "utf-8-sig", "utf-8"):
        try:
            with archive.open(entry) as binary_file:
                text_file = io.TextIOWrapper(binary_file, encoding=encoding, newline="")
                reader = csv.DictReader(text_file)
                rows = [_normalize_source_row(row) for row in reader]
        except UnicodeDecodeError as exc:
            last_error = exc
            continue

        if not reader.fieldnames:
            raise RuntimeError("Bike trip OD CSV does not contain a header row.")

        columns = {column.lstrip("\ufeff") for column in reader.fieldnames}
        missing_columns = SOURCE_COLUMNS - columns
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise RuntimeError(
                f"Bike trip OD CSV schema changed. missing_columns={missing}"
            )

        return rows

    raise RuntimeError("Bike trip OD CSV encoding could not be decoded.") from last_error


def _normalize_source_row(row: dict[str | None, Any]) -> dict[str, str | None]:
    return {
        str(key).lstrip("\ufeff"): value
        for key, value in row.items()
        if key is not None
    }
