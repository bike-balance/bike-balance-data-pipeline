from __future__ import annotations

import os
import re
from typing import Any

import requests
from dotenv import load_dotenv

from src.monitoring.pipeline_summary import load_latest_pipeline_summary
from src.monitoring.hourly_demand_forecast_summary import (
    load_hourly_demand_forecast_summary,
)


def send_slack_message(text: str, webhook_url: str | None = None) -> bool:
    load_dotenv()
    url = webhook_url if webhook_url is not None else os.getenv("SLACK_WEBHOOK_URL", "")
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
    message = _build_failure_message(
        context=context,
    )
    _send_safely(message)


def notify_airflow_success(context: dict[str, Any]) -> None:
    if not _is_success_notification_enabled():
        return

    summary = load_latest_pipeline_summary()
    message = _build_success_message(summary, context)
    _send_safely(message)


def notify_airflow_basic_success(context: dict[str, Any]) -> None:
    if not _is_success_notification_enabled():
        return

    _send_safely(_build_basic_success_message(context))


def notify_hourly_demand_forecast_success(context: dict[str, Any]) -> None:
    if not _is_success_notification_enabled():
        return

    summary = load_hourly_demand_forecast_summary()
    if summary is None:
        _send_safely(_build_basic_success_message(context))
        return
    _send_safely(build_hourly_demand_forecast_success_message(summary))


def build_hourly_demand_forecast_success_message(
    summary: dict[str, Any],
) -> str:
    status_counts = summary.get("status_counts", {})
    return "\n".join(
        [
            "[시간당 대여소 수요 예측 성공]",
            f"table: {summary.get('table', 'unknown')}",
            f"rows: {_format_number(summary.get('rows'))}",
            (
                "prediction_issued_at: "
                f"{summary.get('prediction_issued_at', 'unknown')}"
            ),
            f"forecast_at: {summary.get('forecast_at', 'unknown')}",
            (
                "PREDICTED_PROFILE: "
                f"{_format_number(status_counts.get('PREDICTED_PROFILE'))}"
            ),
            (
                "FALLBACK_PROFILE: "
                f"{_format_number(status_counts.get('FALLBACK_PROFILE'))}"
            ),
            (
                "FALLBACK_SAME_WEEK: "
                f"{_format_number(status_counts.get('FALLBACK_SAME_WEEK'))}"
            ),
            (
                "UNAVAILABLE_NEW_STATION: "
                f"{_format_number(status_counts.get('UNAVAILABLE_NEW_STATION'))}"
            ),
            (
                "UNAVAILABLE_SOURCE_DELAY: "
                f"{_format_number(status_counts.get('UNAVAILABLE_SOURCE_DELAY'))}"
            ),
        ]
    )


def _build_success_message(
    summary: dict[str, Any] | None,
    context: dict[str, Any],
) -> str:
    if summary is None:
        return _build_basic_success_message(context)

    metrics = summary.get("metrics", {})
    pipeline_name = summary.get("pipeline_name", "Bike Balance ETL")
    table = summary.get("table", "unknown")
    rows = _format_number(summary.get("rows"))
    null_rows = _format_number(summary.get("null_rows"))
    period_start = summary.get("period_start", "unknown")
    period_end = summary.get("period_end", "unknown")

    lines = [
        f"[{pipeline_name} 성공]",
        f"table: {table}",
        f"rows: {rows}",
        f"period: {period_start} ~ {period_end}",
        f"null rows: {null_rows}",
        f"staging rows: {_format_number(metrics.get('staged_rows'))}",
        f"mart rows: {_format_number(metrics.get('mart_rows'))}",
        f"forecast rows: {_format_number(metrics.get('forecast_rows'))}",
        f"recommendation rows: {_format_number(metrics.get('recommendation_rows'))}",
    ]

    return "\n".join(lines)


def _build_basic_success_message(context: dict[str, Any]) -> str:
    dag = context.get("dag")
    task_instance = context.get("task_instance")

    dag_id = getattr(dag, "dag_id", "unknown_dag")
    task_id = getattr(task_instance, "task_id", "unknown_task")
    run_id = context.get("run_id", "unknown_run")
    logical_date = context.get("logical_date") or context.get("execution_date")

    return "\n".join(
        [
            "[Bike Balance ETL 성공]",
            f"DAG: {dag_id}",
            f"Task: {task_id}",
            f"Run ID: {run_id}",
            f"Logical date: {logical_date}",
        ]
    )


def _build_failure_message(context: dict[str, Any]) -> str:
    dag = context.get("dag")
    task_instance = context.get("task_instance")
    exception = context.get("exception")

    dag_id = getattr(dag, "dag_id", "unknown_dag")
    task_id = getattr(task_instance, "task_id", "unknown_task")
    log_url = getattr(task_instance, "log_url", None)
    run_id = context.get("run_id", "unknown_run")
    logical_date = context.get("logical_date") or context.get("execution_date")

    lines = [
        "[Bike Balance ETL 실패]",
        f"DAG: {dag_id}",
        f"Task: {task_id}",
        f"Run ID: {run_id}",
        f"Logical date: {logical_date}",
    ]

    if exception is not None:
        lines.append(f"Error: {_redact_sensitive_error_text(str(exception))}")

    if log_url:
        lines.append(f"Log: {log_url}")

    return "\n".join(lines)


def _format_number(value: Any) -> str:
    if value is None:
        return "unknown"

    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def _send_safely(message: str) -> None:
    try:
        send_slack_message(message)
    except requests.RequestException as exc:
        print(
            "Failed to send Slack notification. "
            f"error_type={type(exc).__name__}"
        )


def _redact_sensitive_error_text(value: str) -> str:
    redacted_value = re.sub(
        r"https?://[^\s]+",
        "<redacted-url>",
        value,
        flags=re.IGNORECASE,
    )
    return re.sub(
        r"(?i)(api[_-]?key|password|secret|token|webhook_url)\s*[=:]\s*[^\s,;]+",
        r"\1=<redacted>",
        redacted_value,
    )


def _is_success_notification_enabled() -> bool:
    load_dotenv()
    value = os.getenv("SLACK_NOTIFY_ON_SUCCESS", "false")
    return value.strip().lower() in {"1", "true", "yes", "on"}
