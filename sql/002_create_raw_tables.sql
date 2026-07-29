CREATE TABLE IF NOT EXISTS raw.bike_station_status (
    id BIGSERIAL PRIMARY KEY,
    collected_at TIMESTAMP NOT NULL,
    station_id VARCHAR(50),
    station_name VARCHAR(200),
    parking_bike_count INTEGER,
    rack_count INTEGER,
    rack_rate NUMERIC(7, 2),
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_collected_at
    ON raw.bike_station_status (collected_at);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_station_id
    ON raw.bike_station_status (station_id);
