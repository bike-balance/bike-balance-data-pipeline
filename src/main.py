from src.collectors.bike_status_collector import fetch_bike_status_rows
from src.config.settings import get_settings


def main() -> None:
    print("Bike Balance data pipeline initialized.")
    settings = get_settings()
    rows = fetch_bike_status_rows(
        api_key=settings.seoul_bike_api_key,
        base_url=settings.seoul_bike_api_base_url,
        start_index=settings.collect_start_index,
        end_index=settings.collect_end_index,
    )
    print(f"Collected rows: {len(rows)}")


if __name__ == "__main__":
    main()
