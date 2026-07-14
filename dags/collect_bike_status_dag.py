from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator


PROJECT_DIR = '"${BIKE_BALANCE_PROJECT_DIR:-/opt/airflow/bike-balance-data-pipeline}"'

default_args = {
    "owner": "bike-balance",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=3),
}


with DAG(
    dag_id="collect_bike_status",
    description=(
        "Collect, load, predict, recommend, and validate Seoul bike station status"
    ),
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule_interval="*/10 * * * *",
    catchup=False,
    tags=["bike-balance", "seoul-bike", "quality-check"],
) as dag:
    run_bike_status_pipeline = BashOperator(
        task_id="run_bike_status_pipeline",
        bash_command=f"cd {PROJECT_DIR} && python -m src.main",
    )

    run_quality_checks = BashOperator(
        task_id="run_quality_checks",
        bash_command=f"cd {PROJECT_DIR} && python -m src.quality.bike_status_quality_check",
    )

    run_bike_status_pipeline >> run_quality_checks
