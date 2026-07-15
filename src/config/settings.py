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
    collect_end_index: int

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
        collect_end_index=_get_int_env("COLLECT_END_INDEX", 1000),
    )


def _get_int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default

    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} 환경변수는 정수여야 합니다. 현재 값: {value}") from exc


def _get_required_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise ValueError(f"{name} 환경변수를 .env에 설정해야 합니다.")

    return value
