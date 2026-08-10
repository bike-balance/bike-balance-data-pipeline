from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Iterator
from zipfile import BadZipFile, ZipFile, ZipInfo, is_zipfile


SEOUL_UTC_OFFSET = timedelta(hours=9)
FORECAST_ISSUE_HOURS = {2, 5, 8, 11, 14, 17, 20, 23}
FORECAST_FILE_CATEGORIES = {
    "1시간기온": "TMP",
    "하늘상태": "SKY",
    "강수형태": "PTY",
    "강수확률": "POP",
    "1시간강수량": "PCP",
    "1시간적설": "SNO",
    "습도": "REH",
    "풍속": "WSD",
}
REQUIRED_FORECAST_CATEGORIES = frozenset(
    {"TMP", "SKY", "PTY", "PCP", "SNO", "REH", "WSD"}
)
HEADER_PATTERN = re.compile(
    r"^\s*format:\s*day,hour,forecast,value\s+"
    r"location:(?P<grid_x>\d+)_(?P<grid_y>\d+)\s+"
    r"Start\s*:\s*(?P<start_date>\d{8})\s*$",
    re.IGNORECASE,
)
SECTION_START_PATTERN = re.compile(r"^\s*Start\s*:\s*(\d{8})\s*$", re.IGNORECASE)


class SeoulWeatherForecastFileError(RuntimeError):
    pass


@dataclass(frozen=True)
class SeoulWeatherForecastFileEntry:
    zip_path: Path
    archive_member_name: str
    member_name: str
    category: str
    grid_x: int
    grid_y: int
    start_date: date


@dataclass(frozen=True)
class SeoulWeatherForecastFileRow:
    forecast_issued_at: datetime
    source_row: dict[str, Any]
    source_file: str
    source_line_number: int


def inspect_seoul_weather_forecast_zip(
    zip_path: str | Path,
    expected_grid_x: int,
    expected_grid_y: int,
) -> list[SeoulWeatherForecastFileEntry]:
    source_path = Path(zip_path)
    if not source_path.is_file():
        raise SeoulWeatherForecastFileError(
            f"KMA forecast ZIP file does not exist: {source_path}"
        )
    if not is_zipfile(source_path):
        raise SeoulWeatherForecastFileError(
            f"KMA forecast source is not a valid ZIP file: {source_path.name}"
        )

    try:
        with ZipFile(source_path) as archive:
            members = [member for member in archive.infolist() if not member.is_dir()]
            if not members:
                raise SeoulWeatherForecastFileError(
                    f"KMA forecast ZIP file is empty: {source_path.name}"
                )

            entries: list[SeoulWeatherForecastFileEntry] = []
            observed_categories: set[str] = set()
            for member in members:
                member_name = _decode_member_filename(member)
                _validate_member_name(member_name)
                if not member_name.lower().endswith(".csv"):
                    continue

                category = _category_from_filename(member_name)
                if category in observed_categories:
                    raise SeoulWeatherForecastFileError(
                        "KMA forecast ZIP contains duplicate category files. "
                        f"category={category}, zip={source_path.name}"
                    )

                with archive.open(member) as source:
                    header = source.readline().decode("cp949").strip()
                grid_x, grid_y, start_date = _parse_header(
                    header,
                    source_path.name,
                    member_name,
                )
                if (grid_x, grid_y) != (expected_grid_x, expected_grid_y):
                    raise SeoulWeatherForecastFileError(
                        "KMA forecast file grid does not match the configured grid. "
                        f"expected={expected_grid_x},{expected_grid_y}, "
                        f"actual={grid_x},{grid_y}, file={member_name}"
                    )

                observed_categories.add(category)
                entries.append(
                    SeoulWeatherForecastFileEntry(
                        zip_path=source_path,
                        archive_member_name=member.filename,
                        member_name=member_name,
                        category=category,
                        grid_x=grid_x,
                        grid_y=grid_y,
                        start_date=start_date,
                    )
                )
    except BadZipFile as exc:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast ZIP file is damaged: {source_path.name}"
        ) from exc

    if not entries:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast ZIP does not contain supported CSV files: {source_path.name}"
        )
    return entries


def iter_seoul_weather_forecast_file_rows(
    entries: list[SeoulWeatherForecastFileEntry],
) -> Iterator[SeoulWeatherForecastFileRow]:
    for entry in entries:
        yield from _iter_entry_rows(entry)


def validate_required_forecast_categories(
    entries: list[SeoulWeatherForecastFileEntry],
) -> None:
    observed_categories = {entry.category for entry in entries}
    missing_categories = REQUIRED_FORECAST_CATEGORIES - observed_categories
    if missing_categories:
        missing_text = ", ".join(sorted(missing_categories))
        raise SeoulWeatherForecastFileError(
            f"KMA forecast ZIP files are missing categories: {missing_text}"
        )


def _iter_entry_rows(
    entry: SeoulWeatherForecastFileEntry,
) -> Iterator[SeoulWeatherForecastFileRow]:
    observed_keys: set[tuple[datetime, datetime]] = set()
    try:
        with ZipFile(entry.zip_path) as archive:
            with archive.open(entry.archive_member_name) as source:
                source.readline()
                text_rows = (
                    line.decode("cp949").strip()
                    for line in source
                )
                reader = csv.reader(line for line in text_rows if line)
                for line_number, values in enumerate(reader, start=2):
                    if _is_valid_section_start(entry, line_number, values):
                        continue
                    yield _parse_data_row(entry, line_number, values, observed_keys)
    except BadZipFile as exc:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast ZIP file is damaged: {entry.zip_path.name}"
        ) from exc
    except UnicodeDecodeError as exc:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast CSV encoding is invalid: {entry.member_name}"
        ) from exc


def _parse_data_row(
    entry: SeoulWeatherForecastFileEntry,
    line_number: int,
    values: list[str],
    observed_keys: set[tuple[datetime, datetime]],
) -> SeoulWeatherForecastFileRow:
    if len(values) != 4:
        raise SeoulWeatherForecastFileError(
            "KMA forecast CSV row must contain day, hour, forecast, and value. "
            f"file={entry.member_name}, line={line_number}"
        )

    day_offset = _parse_positive_int(values[0], "day", entry, line_number) - 1
    issue_time = _parse_hour(values[1], entry, line_number)
    lead_hours = _parse_positive_int(values[2], "forecast", entry, line_number)
    forecast_value = values[3].strip() or None

    issue_utc = datetime.combine(
        entry.start_date + timedelta(days=day_offset),
        issue_time,
        tzinfo=UTC,
    )
    forecast_issued_at = (issue_utc + SEOUL_UTC_OFFSET).replace(tzinfo=None)
    forecast_at = (issue_utc + timedelta(hours=lead_hours) + SEOUL_UTC_OFFSET).replace(
        tzinfo=None
    )
    if forecast_issued_at.hour not in FORECAST_ISSUE_HOURS:
        raise SeoulWeatherForecastFileError(
            "KMA forecast CSV produced an unsupported KST issue hour. "
            f"file={entry.member_name}, line={line_number}"
        )

    source_key = (forecast_issued_at, forecast_at)
    if source_key in observed_keys:
        raise SeoulWeatherForecastFileError(
            "KMA forecast CSV contains a duplicate issue and target time. "
            f"file={entry.member_name}, line={line_number}"
        )
    observed_keys.add(source_key)

    return SeoulWeatherForecastFileRow(
        forecast_issued_at=forecast_issued_at,
        source_row={
            "baseDate": forecast_issued_at.strftime("%Y%m%d"),
            "baseTime": forecast_issued_at.strftime("%H%M"),
            "fcstDate": forecast_at.strftime("%Y%m%d"),
            "fcstTime": forecast_at.strftime("%H%M"),
            "category": entry.category,
            "fcstValue": forecast_value,
            "nx": entry.grid_x,
            "ny": entry.grid_y,
        },
        source_file=entry.member_name,
        source_line_number=line_number,
    )


def _is_valid_section_start(
    entry: SeoulWeatherForecastFileEntry,
    line_number: int,
    values: list[str],
) -> bool:
    if len(values) != 1:
        return False

    match = SECTION_START_PATTERN.fullmatch(values[0])
    if match is None:
        return False

    try:
        section_date = datetime.strptime(match.group(1), "%Y%m%d").date()
    except ValueError as exc:
        raise SeoulWeatherForecastFileError(
            "KMA forecast CSV section date is invalid. "
            f"file={entry.member_name}, line={line_number}"
        ) from exc
    if section_date < entry.start_date:
        raise SeoulWeatherForecastFileError(
            "KMA forecast CSV section date is earlier than the header start date. "
            f"file={entry.member_name}, line={line_number}"
        )
    return True


def _parse_header(
    header: str,
    zip_name: str,
    member_name: str,
) -> tuple[int, int, date]:
    match = HEADER_PATTERN.fullmatch(header)
    if match is None:
        raise SeoulWeatherForecastFileError(
            "KMA forecast CSV header has an unexpected format. "
            f"zip={zip_name}, file={member_name}"
        )

    try:
        start_date = datetime.strptime(match.group("start_date"), "%Y%m%d").date()
    except ValueError as exc:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast CSV start date is invalid: {member_name}"
        ) from exc
    return int(match.group("grid_x")), int(match.group("grid_y")), start_date


def _category_from_filename(filename: str) -> str:
    matches = [
        category
        for label, category in FORECAST_FILE_CATEGORIES.items()
        if f"_{label}_" in filename
    ]
    if len(matches) != 1:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast CSV filename has an unsupported category: {filename}"
        )
    return matches[0]


def _validate_member_name(filename: str) -> None:
    member_path = PurePosixPath(filename.replace("\\", "/"))
    if member_path.is_absolute() or ".." in member_path.parts:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast ZIP contains an unsafe member path: {filename}"
        )


def _decode_member_filename(member: ZipInfo) -> str:
    if member.flag_bits & 0x800:
        return member.filename

    try:
        return member.filename.encode("cp437").decode("cp949")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return member.filename


def _parse_positive_int(
    value: str,
    field_name: str,
    entry: SeoulWeatherForecastFileEntry,
    line_number: int,
) -> int:
    try:
        parsed_value = int(value.strip())
    except ValueError as exc:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast CSV {field_name} is invalid. "
            f"file={entry.member_name}, line={line_number}"
        ) from exc
    if parsed_value <= 0:
        raise SeoulWeatherForecastFileError(
            f"KMA forecast CSV {field_name} must be positive. "
            f"file={entry.member_name}, line={line_number}"
        )
    return parsed_value


def _parse_hour(
    value: str,
    entry: SeoulWeatherForecastFileEntry,
    line_number: int,
) -> time:
    try:
        return datetime.strptime(value.strip().zfill(4), "%H%M").time()
    except ValueError as exc:
        raise SeoulWeatherForecastFileError(
            "KMA forecast CSV hour is invalid. "
            f"file={entry.member_name}, line={line_number}"
        ) from exc
