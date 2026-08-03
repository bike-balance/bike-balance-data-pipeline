from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy.engine import URL


@dataclass(frozen=True)
class Settings:
    seoul_bike_api_key: str
    seoul_bike_api_base_url: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    collect_start_index: int
    collect_page_size: int
    collect_max_pages: int
    trip_od_delay_days: int
    trip_od_request_timeout_seconds: int
    kma_asos_api_key: str
    kma_asos_api_base_url: str
    kma_asos_station_id: str
    weather_request_timeout_seconds: int
    kma_forecast_api_key: str
    kma_forecast_api_base_url: str
    kma_forecast_grid_x: int
    kma_forecast_grid_y: int
    forecast_request_timeout_seconds: int
    forecast_release_delay_minutes: int

    @property
    def database_url(self) -> str:
        url = URL.create(
            drivername="postgresql+psycopg2",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )
        return url.render_as_string(hide_password=False)


def get_settings() -> Settings:
    load_dotenv()

    return Settings(
        seoul_bike_api_key=os.getenv("SEOUL_BIKE_API_KEY", ""),
        seoul_bike_api_base_url=os.getenv(
            "SEOUL_BIKE_API_BASE_URL",
            "http://openapi.seoul.go.kr:8088",
        ),
        db_host=os.getenv("DB_HOST", "localhost"),
        db_port=_get_int_env("DB_PORT", 5432),
        db_name=_get_required_env("DB_NAME"),
        db_user=_get_required_env("DB_USER"),
        db_password=_get_required_env("DB_PASSWORD"),
        collect_start_index=_get_int_env("COLLECT_START_INDEX", 1),
        collect_page_size=_get_int_env("COLLECT_PAGE_SIZE", 1000),
        collect_max_pages=_get_int_env("COLLECT_MAX_PAGES", 50),
        trip_od_delay_days=_get_int_env("TRIP_OD_DELAY_DAYS", 5),
        trip_od_request_timeout_seconds=_get_int_env(
            "TRIP_OD_REQUEST_TIMEOUT_SECONDS",
            60,
        ),
        kma_asos_api_key=os.getenv("KMA_ASOS_API_KEY", ""),
        kma_asos_api_base_url=os.getenv(
            "KMA_ASOS_API_BASE_URL",
            "https://apis.data.go.kr/1360000/AsosHourlyInfoService/getWthrDataList",
        ),
        kma_asos_station_id=os.getenv("KMA_ASOS_STATION_ID", "108"),
        weather_request_timeout_seconds=_get_int_env(
            "WEATHER_REQUEST_TIMEOUT_SECONDS",
            60,
        ),
        kma_forecast_api_key=os.getenv("KMA_FORECAST_API_KEY", ""),
        kma_forecast_api_base_url=os.getenv(
            "KMA_FORECAST_API_BASE_URL",
            "https://apihub.kma.go.kr/api/typ02/openApi/"
            "VilageFcstInfoService_2.0/getVilageFcst",
        ),
        kma_forecast_grid_x=_get_int_env("KMA_FORECAST_GRID_X", 60),
        kma_forecast_grid_y=_get_int_env("KMA_FORECAST_GRID_Y", 127),
        forecast_request_timeout_seconds=_get_int_env(
            "FORECAST_REQUEST_TIMEOUT_SECONDS",
            60,
        ),
        forecast_release_delay_minutes=_get_int_env(
            "FORECAST_RELEASE_DELAY_MINUTES",
            15,
        ),
    )


def _get_int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default

    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer. current value: {value}") from exc


def _get_required_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise ValueError(f"{name} must be configured in .env.")

    return value
