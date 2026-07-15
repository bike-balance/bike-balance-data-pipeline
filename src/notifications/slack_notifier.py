from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv


def send_slack_message(text: str, webhook_url: str | None = None) -> bool:
    load_dotenv()
    url = webhook_url or os.getenv("SLACK_WEBHOOK_URL", "")
    url = url.strip()

    if not url:
        print("SLACK_WEBHOOK_URL is not set. Slack notification was skipped.")
        return False

    response = requests.post(
        url,
        json={"text": text},
        timeout=10,
    )
    response.raise_for_status()
    return True


def notify_airflow_failure(context: dict[str, Any]) -> None:
    message = _build_airflow_message(
        status="FAIL",
        context=context,
    )
    _send_safely(message)


def notify_airflow_success(context: dict[str, Any]) -> None:
    if not _is_success_notification_enabled():
        return

    message = _build_airflow_message(
        status="SUCCESS",
        context=context,
    )
    _send_safely(message)


def _build_airflow_message(status: str, context: dict[str, Any]) -> str:
    dag = context.get("dag")
    task_instance = context.get("task_instance")
    exception = context.get("exception")

    dag_id = getattr(dag, "dag_id", "unknown_dag")
    task_id = getattr(task_instance, "task_id", "unknown_task")
    log_url = getattr(task_instance, "log_url", None)
    run_id = context.get("run_id", "unknown_run")
    logical_date = context.get("logical_date") or context.get("execution_date")

    lines = [
        f"[{status}] bike-balance Airflow DAG",
        f"DAG: {dag_id}",
        f"Task: {task_id}",
        f"Run ID: {run_id}",
        f"Logical date: {logical_date}",
    ]

    if exception is not None:
        lines.append(f"Error: {exception}")

    if log_url:
        lines.append(f"Log: {log_url}")

    return "\n".join(lines)


def _send_safely(message: str) -> None:
    try:
        send_slack_message(message)
    except requests.RequestException as exc:
        print(f"Failed to send Slack notification. {exc}")


def _is_success_notification_enabled() -> bool:
    load_dotenv()
    value = os.getenv("SLACK_NOTIFY_ON_SUCCESS", "false")
    return value.strip().lower() in {"1", "true", "yes", "on"}
