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
    notify_airflow_success,
)


PROJECT_DIR = f'"{PROJECT_DIR_PATH}"'

default_args = {
    "owner": "bike-balance",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=3),
    "on_failure_callback": notify_airflow_failure,
}


with DAG(
    dag_id="collect_bike_status",
    description=(
        "Collect, load, predict, recommend, and validate Seoul bike station status"
    ),
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule="*/10 * * * *",
    catchup=False,
    max_active_runs=1,
    tags=["bike-balance", "seoul-bike", "quality-check"],
) as dag:
    run_bike_status_pipeline = BashOperator(
        task_id="run_bike_status_pipeline",
        bash_command=f"cd {PROJECT_DIR} && python -m src.main",
    )

    run_quality_checks = BashOperator(
        task_id="run_quality_checks",
        bash_command=(
            f"cd {PROJECT_DIR} && "
            "python -m src.quality.bike_status_quality_check"
        ),
        on_success_callback=notify_airflow_success,
    )

    run_bike_status_pipeline >> run_quality_checks
