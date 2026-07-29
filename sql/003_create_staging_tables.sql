CREATE TABLE IF NOT EXISTS staging.bike_station_status_cleaned (
    id BIGSERIAL PRIMARY KEY,
    raw_id BIGINT REFERENCES raw.bike_station_status (id),
    collected_at TIMESTAMP NOT NULL,
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    parking_bike_count INTEGER CHECK (parking_bike_count IS NULL OR parking_bike_count >= 0),
    rack_count INTEGER CHECK (rack_count IS NULL OR rack_count >= 0),
    rack_rate NUMERIC(7, 2) CHECK (rack_rate IS NULL OR rack_rate >= 0),
    latitude DOUBLE PRECISION CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    is_valid BOOLEAN DEFAULT TRUE,
    validation_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_cleaned_collected_at
    ON staging.bike_station_status_cleaned (collected_at);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_cleaned_station_id
    ON staging.bike_station_status_cleaned (station_id);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_cleaned_is_valid
    ON staging.bike_station_status_cleaned (is_valid);
