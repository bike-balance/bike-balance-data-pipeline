from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

from airflow import DAG
from airflow.providers.standard.operators.bash import BashOperator


PROJECT_DIR_PATH = os.getenv(
    "BIKE_BALANCE_PROJECT_DIR",
    "/opt/airflow/bike-balance-data-pipeline",
)
if PROJECT_DIR_PATH not in sys.path:
    sys.path.append(PROJECT_DIR_PATH)

from src.notifications.slack_notifier import (
    notify_airflow_basic_success,
    notify_airflow_failure,
)


PROJECT_DIR = f'"{PROJECT_DIR_PATH}"'

default_args = {
    "owner": "bike-balance",
    "depends_on_past": False,
    "retries": 3,
    "retry_delay": timedelta(minutes=20),
    "on_failure_callback": notify_airflow_failure,
}


with DAG(
    dag_id="load_seoul_weather_forecast",
    description="Load KMA Seoul hourly short-range forecast snapshots",
    default_args=default_args,
    start_date=datetime(2026, 8, 1),
    schedule="20 2,5,8,11,14,17,20,23 * * *",
    catchup=False,
    max_active_runs=1,
    tags=["bike-balance", "weather", "forecast", "quality-check"],
) as dag:
    run_seoul_weather_forecast_pipeline = BashOperator(
        task_id="run_seoul_weather_forecast_pipeline",
        bash_command=f"cd {PROJECT_DIR} && python -m src.weather_forecast_main",
    )

    run_quality_checks = BashOperator(
        task_id="run_quality_checks",
        bash_command=(
            f"cd {PROJECT_DIR} && "
            "python -m src.quality.seoul_weather_forecast_quality_check"
        ),
        on_success_callback=notify_airflow_basic_success,
    )

    run_seoul_weather_forecast_pipeline >> run_quality_checks
