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

from src.notifications.slack_notifier import notify_airflow_failure


PROJECT_DIR = f'"{PROJECT_DIR_PATH}"'

default_args = {
    "owner": "bike-balance",
    "depends_on_past": False,
    "retries": 3,
    "retry_delay": timedelta(hours=1),
    "on_failure_callback": notify_airflow_failure,
}


with DAG(
    dag_id="load_seoul_weather",
    description="Load KMA ASOS Seoul hourly observed weather data",
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule="30 5 * * *",
    catchup=False,
    max_active_runs=1,
    tags=["bike-balance", "weather", "asos", "quality-check"],
) as dag:
    run_seoul_weather_pipeline = BashOperator(
        task_id="run_seoul_weather_pipeline",
        bash_command=f"cd {PROJECT_DIR} && python -m src.weather_main",
    )

    run_quality_checks = BashOperator(
        task_id="run_quality_checks",
        bash_command=(
            f"cd {PROJECT_DIR} && "
            "python -m src.quality.seoul_weather_quality_check"
        ),
    )

    run_seoul_weather_pipeline >> run_quality_checks
