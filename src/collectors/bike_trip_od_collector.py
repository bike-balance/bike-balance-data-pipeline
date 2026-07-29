from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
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
SOURCE_DATE_PATTERN = re.compile(r"_(\d{8})\.csv$", re.IGNORECASE)


@dataclass(frozen=True)
class BikeTripOdSourceBatch:
    source_file_date: date
    source_file_name: str
    rows: list[dict[str, str | None]]


def fetch_bike_trip_od_rows(
    target_date: date,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, str | None]]:
    return fetch_bike_trip_od_daily_batch(target_date, timeout).rows


def fetch_bike_trip_od_daily_batch(
    target_date: date,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> BikeTripOdSourceBatch:
    source_file_name = build_bike_trip_od_source_file_name(target_date)
    content = _download_bike_trip_od_archive(
        download_sequence=target_date.strftime("%y%m%d"),
        target_label=target_date.isoformat(),
        timeout=timeout,
    )
    rows = extract_bike_trip_od_rows(content)
    return BikeTripOdSourceBatch(
        source_file_date=target_date,
        source_file_name=source_file_name,
        rows=rows,
    )


def iter_bike_trip_od_monthly_batches(
    target_month: date,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> Iterator[BikeTripOdSourceBatch]:
    normalized_month = _normalize_month(target_month)
    source_file_name = build_bike_trip_od_monthly_source_file_name(normalized_month)
    content = _download_bike_trip_od_archive(
        download_sequence=normalized_month.strftime("%y%m"),
        target_label=normalized_month.strftime("%Y-%m"),
        timeout=timeout,
    )

    yield from _iter_monthly_batches(
        content=content,
        source_file_name=source_file_name,
        target_month=normalized_month,
    )


def build_bike_trip_od_source_file_name(target_date: date) -> str:
    return f"tpss_bcycl_od_statnhm_{target_date:%Y%m%d}.zip"


def build_bike_trip_od_monthly_source_file_name(target_month: date) -> str:
    normalized_month = _normalize_month(target_month)
    return f"tpss_bcycl_od_statnhm_{normalized_month:%Y%m}.zip"


def extract_bike_trip_od_rows(content: bytes) -> list[dict[str, str | None]]:
    with _open_archive(content) as archive:
        csv_entries = _get_csv_entries(archive)
        if len(csv_entries) != 1:
            raise RuntimeError(
                "Bike trip OD daily ZIP must contain exactly one CSV file. "
                f"found={len(csv_entries)}"
            )

        return _read_csv_rows(archive, csv_entries[0])


def _download_bike_trip_od_archive(
    download_sequence: str,
    target_label: str,
    timeout: int,
) -> bytes:
    try:
        response = requests.get(
            TRIP_OD_DOWNLOAD_URL,
            params={
                "useCache": "false",
                "infId": TRIP_OD_DATASET_ID,
                "seqNo": "",
                "seq": download_sequence,
                "infSeq": "1",
            },
            timeout=timeout,
        )
        response.raise_for_status()
    except requests.Timeout as exc:
        raise RuntimeError(
            f"Bike trip OD download timed out. target={target_label}"
        ) from exc
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else "unknown"
        raise RuntimeError(
            "Bike trip OD download failed. "
            f"target={target_label}, status={status_code}"
        ) from exc
    except requests.RequestException as exc:
        raise RuntimeError(f"Bike trip OD network error. {exc}") from exc

    return response.content


def _iter_monthly_batches(
    content: bytes,
    source_file_name: str,
    target_month: date,
) -> Iterator[BikeTripOdSourceBatch]:
    with _open_archive(content) as archive:
        csv_entries = _get_csv_entries(archive)
        if not csv_entries:
            raise RuntimeError("Bike trip OD monthly ZIP does not contain CSV files.")

        dated_entries = sorted(
            (
                (_extract_source_file_date(entry.filename), entry)
                for entry in csv_entries
            ),
            key=lambda item: item[0],
        )

        for source_file_date, entry in dated_entries:
            if source_file_date.year != target_month.year or source_file_date.month != target_month.month:
                raise RuntimeError(
                    "Bike trip OD monthly ZIP contains a CSV outside the requested month. "
                    f"requested={target_month:%Y-%m}, csv={entry.filename}"
                )

            yield BikeTripOdSourceBatch(
                source_file_date=source_file_date,
                source_file_name=source_file_name,
                rows=_read_csv_rows(archive, entry),
            )


def _open_archive(content: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise RuntimeError(
            "Bike trip OD source did not return a valid ZIP file. "
            "The target date or month may not be published yet."
        ) from exc


def _get_csv_entries(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    return [
        entry
        for entry in archive.infolist()
        if not entry.is_dir() and entry.filename.lower().endswith(".csv")
    ]


def _extract_source_file_date(file_name: str) -> date:
    match = SOURCE_DATE_PATTERN.search(file_name)
    if match is None:
        raise RuntimeError(
            "Bike trip OD CSV file name does not include a YYYYMMDD date. "
            f"file_name={file_name}"
        )

    try:
        return date.fromisoformat(
            f"{match.group(1)[:4]}-{match.group(1)[4:6]}-{match.group(1)[6:]}"
        )
    except ValueError as exc:
        raise RuntimeError(
            "Bike trip OD CSV file name contains an invalid date. "
            f"file_name={file_name}"
        ) from exc


def _normalize_month(value: date) -> date:
    return value.replace(day=1)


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
