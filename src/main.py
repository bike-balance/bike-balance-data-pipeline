from datetime import datetime

from src.collectors.bike_status_collector import fetch_all_bike_status_rows
from src.config.settings import get_settings
from src.loaders.postgres_loader import (
    insert_bike_station_status,
    insert_staging_bike_station_status,
    refresh_latest_station_status,
)
from src.monitoring.pipeline_summary import (
    build_pipeline_summary,
    write_pipeline_summary,
)
from src.predictors.baseline_predictor import run_current_value_baseline_forecast
from src.predictors.rebalance_recommender import run_baseline_rebalance_recommendations
from src.transforms.bike_status_transformer import transform_bike_status_rows


def main() -> None:
    print("Bike Balance data pipeline initialized.")
    settings = get_settings()
    collected_at = datetime.now()

    rows = fetch_all_bike_status_rows(
        api_key=settings.seoul_bike_api_key,
        base_url=settings.seoul_bike_api_base_url,
        start_index=settings.collect_start_index,
        page_size=settings.collect_page_size,
        max_pages=settings.collect_max_pages,
    )
    print(f"Collected rows: {len(rows)}")

    transformed_rows = transform_bike_status_rows(
        api_rows=rows,
        collected_at=collected_at,
    )
    print(f"Transformed rows: {len(transformed_rows)}")

    inserted_count = insert_bike_station_status(
        database_url=settings.database_url,
        rows=transformed_rows,
    )
    print(f"Inserted rows: {inserted_count}")

    staged_count = insert_staging_bike_station_status(
        database_url=settings.database_url,
        collected_at=collected_at,
    )
    print(f"Staged rows: {staged_count}")

    mart_count = refresh_latest_station_status(
        database_url=settings.database_url,
        collected_at=collected_at,
    )
    print(f"Mart latest rows: {mart_count}")

    forecast_count = run_current_value_baseline_forecast(
        database_url=settings.database_url,
        horizon_minutes=10,
    )
    print(f"Prediction forecast rows: {forecast_count}")

    recommendation_count = run_baseline_rebalance_recommendations(
        database_url=settings.database_url,
    )
    print(f"Rebalance recommendation rows: {recommendation_count}")

    summary = build_pipeline_summary(
        collected_at=collected_at,
        collected_rows=len(rows),
        transformed_rows=transformed_rows,
        inserted_rows=inserted_count,
        staged_rows=staged_count,
        mart_rows=mart_count,
        forecast_rows=forecast_count,
        recommendation_rows=recommendation_count,
    )
    summary_path = write_pipeline_summary(summary)
    print(f"Pipeline summary saved: {summary_path}")


if __name__ == "__main__":
    main()
