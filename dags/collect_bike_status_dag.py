from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator


default_args = {
    "owner": "bike-balance",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=3),
}


with DAG(
    dag_id="collect_bike_status",
    description="Collect Seoul bike station status and load it into PostgreSQL",
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule_interval="*/10 * * * *",
    catchup=False,
    tags=["bike-balance", "seoul-bike"],
) as dag:
    collect_bike_status = BashOperator(
        task_id="collect_bike_status",
        bash_command="python -m src.main",
    )
