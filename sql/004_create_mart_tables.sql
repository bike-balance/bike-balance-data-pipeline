CREATE TABLE IF NOT EXISTS mart.latest_station_status (
    station_id VARCHAR(50) PRIMARY KEY,
    station_name VARCHAR(200),
    parking_bike_count INTEGER CHECK (parking_bike_count IS NULL OR parking_bike_count >= 0),
    rack_count INTEGER CHECK (rack_count IS NULL OR rack_count >= 0),
    rack_rate NUMERIC(7, 2) CHECK (rack_rate IS NULL OR rack_rate >= 0),
    latitude DOUBLE PRECISION CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    collected_at TIMESTAMP NOT NULL,
    source_staging_id BIGINT REFERENCES staging.bike_station_status_cleaned (id),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_latest_station_status_collected_at
    ON mart.latest_station_status (collected_at);

CREATE INDEX IF NOT EXISTS idx_latest_station_status_parking_bike_count
    ON mart.latest_station_status (parking_bike_count);
