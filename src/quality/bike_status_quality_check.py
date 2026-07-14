from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.config.settings import get_settings
from src.predictors.baseline_predictor import MODEL_NAME, MODEL_VERSION


@dataclass(frozen=True)
class QualityCheckResult:
    name: str
    passed: bool
    message: str


def run_quality_checks(database_url: str) -> list[QualityCheckResult]:
    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with engine.begin() as connection:
            raw_count = _count_rows(connection, "raw.bike_station_status")
            staging_count = _count_rows(connection, "staging.bike_station_status_cleaned")
            mart_count = _count_rows(connection, "mart.latest_station_status")
            missing_key_count = _count_latest_raw_missing_keys(connection)
            invalid_numeric_count = _count_latest_raw_invalid_numbers(connection)
            staging_invalid_count = _count_staging_invalid_rows(connection)
            unstaged_raw_count = _count_latest_raw_not_staged(connection)
            duplicate_station_count = _count_latest_raw_duplicate_stations(connection)
            stale_mart_count = _count_stale_mart_rows(connection)
            mart_gap = _count_latest_staging_mart_gap(connection)
            forecast_count = _count_latest_baseline_forecasts(connection)
            recommendation_count = _count_latest_recommendations(connection)
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Failed to run bike status quality checks. {exc}") from exc

    return [
        _expect_positive("raw has rows", raw_count),
        _expect_positive("staging has rows", staging_count),
        _expect_positive("mart has rows", mart_count),
        _expect_zero("latest raw missing key values", missing_key_count),
        _expect_zero("latest raw invalid numeric values", invalid_numeric_count),
        _expect_zero("staging invalid rows", staging_invalid_count),
        _expect_zero("latest raw not staged", unstaged_raw_count),
        _expect_zero("latest raw duplicate stations", duplicate_station_count),
        _expect_zero("stale mart rows", stale_mart_count),
        _expect_zero("latest staging mart count gap", mart_gap),
        _expect_equal("latest baseline forecasts match mart", forecast_count, mart_count),
        _expect_equal(
            "latest rebalance recommendations match forecasts",
            recommendation_count,
            forecast_count,
        ),
    ]


def main() -> None:
    settings = get_settings()
    results = run_quality_checks(settings.database_url)

    failed_results = [result for result in results if not result.passed]
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        print(f"[{status}] {result.name}: {result.message}")

    if failed_results:
        failed_names = ", ".join(result.name for result in failed_results)
        raise RuntimeError(f"Bike status quality checks failed: {failed_names}")

    print("Bike status quality checks passed.")


def _count_rows(connection, table_name: str) -> int:
    return connection.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar_one()


def _count_latest_raw_missing_keys(connection) -> int:
    return connection.execute(
        text(
            """
            WITH latest_raw AS (
                SELECT *
                FROM raw.bike_station_status
                WHERE collected_at = (
                    SELECT MAX(collected_at)
                    FROM raw.bike_station_status
                )
            )
            SELECT COUNT(*)
            FROM latest_raw
            WHERE station_id IS NULL
               OR station_id = ''
               OR station_name IS NULL
               OR station_name = ''
               OR latitude IS NULL
               OR longitude IS NULL
            """
        )
    ).scalar_one()


def _count_latest_raw_invalid_numbers(connection) -> int:
    return connection.execute(
        text(
            """
            WITH latest_raw AS (
                SELECT *
                FROM raw.bike_station_status
                WHERE collected_at = (
                    SELECT MAX(collected_at)
                    FROM raw.bike_station_status
                )
            )
            SELECT COUNT(*)
            FROM latest_raw
            WHERE parking_bike_count < 0
               OR rack_count < 0
               OR rack_rate < 0
               OR latitude NOT BETWEEN -90 AND 90
               OR longitude NOT BETWEEN -180 AND 180
            """
        )
    ).scalar_one()


def _count_staging_invalid_rows(connection) -> int:
    return connection.execute(
        text(
            """
            SELECT COUNT(*)
            FROM staging.bike_station_status_cleaned
            WHERE is_valid = FALSE
            """
        )
    ).scalar_one()


def _count_latest_raw_not_staged(connection) -> int:
    return connection.execute(
        text(
            """
            WITH latest_raw AS (
                SELECT *
                FROM raw.bike_station_status
                WHERE collected_at = (
                    SELECT MAX(collected_at)
                    FROM raw.bike_station_status
                )
            )
            SELECT COUNT(*)
            FROM latest_raw AS raw_status
            LEFT JOIN staging.bike_station_status_cleaned AS staged_status
                ON staged_status.raw_id = raw_status.id
            WHERE staged_status.id IS NULL
            """
        )
    ).scalar_one()


def _count_latest_raw_duplicate_stations(connection) -> int:
    return connection.execute(
        text(
            """
            WITH latest_raw AS (
                SELECT *
                FROM raw.bike_station_status
                WHERE collected_at = (
                    SELECT MAX(collected_at)
                    FROM raw.bike_station_status
                )
            ),
            duplicate_stations AS (
                SELECT station_id
                FROM latest_raw
                WHERE station_id IS NOT NULL
                  AND station_id <> ''
                GROUP BY collected_at, station_id
                HAVING COUNT(*) > 1
            )
            SELECT COUNT(*)
            FROM duplicate_stations
            """
        )
    ).scalar_one()


def _count_stale_mart_rows(connection) -> int:
    return connection.execute(
        text(
            """
            WITH latest_valid_staging AS (
                SELECT MAX(collected_at) AS latest_collected_at
                FROM staging.bike_station_status_cleaned
                WHERE is_valid = TRUE
            )
            SELECT COUNT(*)
            FROM mart.latest_station_status AS mart_status
            CROSS JOIN latest_valid_staging
            WHERE latest_valid_staging.latest_collected_at IS NOT NULL
              AND mart_status.collected_at < latest_valid_staging.latest_collected_at
            """
        )
    ).scalar_one()


def _count_latest_staging_mart_gap(connection) -> int:
    return connection.execute(
        text(
            """
            WITH latest_valid_staging AS (
                SELECT *
                FROM staging.bike_station_status_cleaned
                WHERE is_valid = TRUE
                  AND collected_at = (
                      SELECT MAX(collected_at)
                      FROM staging.bike_station_status_cleaned
                      WHERE is_valid = TRUE
                  )
            ),
            staging_count AS (
                SELECT COUNT(DISTINCT station_id) AS station_count
                FROM latest_valid_staging
            ),
            mart_count AS (
                SELECT COUNT(*) AS station_count
                FROM mart.latest_station_status
            )
            SELECT ABS(staging_count.station_count - mart_count.station_count)
            FROM staging_count
            CROSS JOIN mart_count
            """
        )
    ).scalar_one()


def _count_latest_baseline_forecasts(connection) -> int:
    return connection.execute(
        text(
            """
            SELECT COUNT(*)
            FROM prediction.station_demand_forecast
            WHERE model_name = :model_name
              AND model_version = :model_version
              AND forecast_target_at = (
                  SELECT MAX(forecast_target_at)
                  FROM prediction.station_demand_forecast
                  WHERE model_name = :model_name
                    AND model_version = :model_version
              )
            """
        ),
        {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
        },
    ).scalar_one()


def _count_latest_recommendations(connection) -> int:
    return connection.execute(
        text(
            """
            WITH latest_forecasts AS (
                SELECT id
                FROM prediction.station_demand_forecast
                WHERE model_name = :model_name
                  AND model_version = :model_version
                  AND forecast_target_at = (
                      SELECT MAX(forecast_target_at)
                      FROM prediction.station_demand_forecast
                      WHERE model_name = :model_name
                        AND model_version = :model_version
                  )
            )
            SELECT COUNT(recommendation.id)
            FROM latest_forecasts AS forecast
            LEFT JOIN prediction.station_rebalance_recommendation AS recommendation
                ON recommendation.forecast_id = forecast.id
            """
        ),
        {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
        },
    ).scalar_one()


def _expect_positive(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(
        name=name,
        passed=value > 0,
        message=f"value={value}",
    )


def _expect_zero(name: str, value: int) -> QualityCheckResult:
    return QualityCheckResult(
        name=name,
        passed=value == 0,
        message=f"value={value}",
    )


def _expect_equal(name: str, left: int, right: int) -> QualityCheckResult:
    return QualityCheckResult(
        name=name,
        passed=left == right,
        message=f"left={left}, right={right}",
    )


if __name__ == "__main__":
    main()
