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
TRIP_OD_RETRY_COUNT = 3
TRIP_OD_RETRY_DELAY = timedelta(hours=4)

default_args = {
    "owner": "bike-balance",
    "depends_on_past": False,
    "retries": TRIP_OD_RETRY_COUNT,
    "retry_delay": TRIP_OD_RETRY_DELAY,
    "on_failure_callback": notify_airflow_failure,
}


with DAG(
    dag_id="load_bike_trip_od",
    description="Load delayed five-minute Seoul bike rental and return demand data",
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule="0 3 * * *",
    catchup=False,
    max_active_runs=1,
    tags=["bike-balance", "trip-od", "demand", "quality-check"],
) as dag:
    run_bike_trip_od_pipeline = BashOperator(
        task_id="run_bike_trip_od_pipeline",
        bash_command=f"cd {PROJECT_DIR} && python -m src.trip_od_main",
    )

    run_quality_checks = BashOperator(
        task_id="run_quality_checks",
        bash_command=(
            f"cd {PROJECT_DIR} && "
            "python -m src.quality.bike_trip_od_quality_check"
        ),
    )

    run_bike_trip_od_pipeline >> run_quality_checks
