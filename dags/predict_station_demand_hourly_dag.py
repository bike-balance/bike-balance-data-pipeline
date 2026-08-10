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
    notify_airflow_failure,
    notify_hourly_demand_forecast_success,
)


PROJECT_DIR = f'"{PROJECT_DIR_PATH}"'
LOGICAL_HOUR = (
    "{{ logical_date.in_timezone('Asia/Seoul').strftime('%Y-%m-%dT%H:00:00') }}"
)

default_args = {
    "owner": "bike-balance",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=10),
    "on_failure_callback": notify_airflow_failure,
}


with DAG(
    dag_id="predict_station_demand_hourly",
    description="Predict hourly rental and return demand for all known stations",
    default_args=default_args,
    start_date=datetime(2026, 8, 10),
    schedule="0 * * * *",
    catchup=False,
    max_active_runs=1,
    tags=["bike-balance", "prediction", "hourly-demand", "quality-check"],
) as dag:
    run_hourly_demand_forecast = BashOperator(
        task_id="run_hourly_demand_forecast",
        bash_command=(
            f"cd {PROJECT_DIR} && "
            "python -m src.hourly_demand_forecast_main "
            f"--prediction-issued-at '{LOGICAL_HOUR}'"
        ),
    )

    run_quality_checks = BashOperator(
        task_id="run_quality_checks",
        bash_command=(
            f"cd {PROJECT_DIR} && "
            "python -m src.quality.hourly_demand_forecast_quality_check "
            f"--prediction-issued-at '{LOGICAL_HOUR}'"
        ),
        on_success_callback=notify_hourly_demand_forecast_success,
    )

    run_hourly_demand_forecast >> run_quality_checks
