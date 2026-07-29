CREATE TABLE IF NOT EXISTS raw.bike_trip_od_5min (
    id BIGSERIAL PRIMARY KEY,
    source_file_date DATE NOT NULL,
    source_file_name VARCHAR(255) NOT NULL,
    source_row_number INTEGER NOT NULL,
    source_date_raw VARCHAR(20),
    aggregation_basis_raw VARCHAR(30),
    time_slot_raw VARCHAR(10),
    origin_station_id VARCHAR(50),
    origin_station_name VARCHAR(200),
    destination_station_id VARCHAR(50),
    destination_station_name VARCHAR(200),
    passenger_count_raw VARCHAR(30),
    total_usage_minutes_raw VARCHAR(30),
    total_usage_distance_raw VARCHAR(30),
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_bike_trip_od_5min_source_row UNIQUE (
        source_file_date,
        source_file_name,
        source_row_number
    )
);

CREATE INDEX IF NOT EXISTS idx_bike_trip_od_5min_source_file_date
    ON raw.bike_trip_od_5min (source_file_date);

CREATE INDEX IF NOT EXISTS idx_bike_trip_od_5min_origin_station_id
    ON raw.bike_trip_od_5min (origin_station_id);

CREATE INDEX IF NOT EXISTS idx_bike_trip_od_5min_destination_station_id
    ON raw.bike_trip_od_5min (destination_station_id);

CREATE TABLE IF NOT EXISTS staging.bike_trip_od_cleaned (
    id BIGSERIAL PRIMARY KEY,
    raw_id BIGINT NOT NULL UNIQUE REFERENCES raw.bike_trip_od_5min (id),
    source_date DATE,
    demand_at TIMESTAMP,
    aggregation_type VARCHAR(20),
    origin_station_id VARCHAR(50),
    origin_station_name VARCHAR(200),
    destination_station_id VARCHAR(50),
    destination_station_name VARCHAR(200),
    passenger_count INTEGER,
    is_valid BOOLEAN NOT NULL DEFAULT TRUE,
    validation_message TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bike_trip_od_cleaned_demand_at
    ON staging.bike_trip_od_cleaned (demand_at);

CREATE INDEX IF NOT EXISTS idx_bike_trip_od_cleaned_origin_station_id
    ON staging.bike_trip_od_cleaned (origin_station_id);

CREATE INDEX IF NOT EXISTS idx_bike_trip_od_cleaned_destination_station_id
    ON staging.bike_trip_od_cleaned (destination_station_id);

CREATE INDEX IF NOT EXISTS idx_bike_trip_od_cleaned_is_valid
    ON staging.bike_trip_od_cleaned (is_valid);

CREATE TABLE IF NOT EXISTS mart.station_demand_5min (
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    demand_at TIMESTAMP NOT NULL,
    rental_count INTEGER NOT NULL DEFAULT 0 CHECK (rental_count >= 0),
    return_count INTEGER NOT NULL DEFAULT 0 CHECK (return_count >= 0),
    net_bike_change INTEGER NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_station_demand_5min PRIMARY KEY (station_id, demand_at),
    CONSTRAINT chk_station_demand_5min_net_change CHECK (
        net_bike_change = return_count - rental_count
    )
);

CREATE INDEX IF NOT EXISTS idx_station_demand_5min_demand_at
    ON mart.station_demand_5min (demand_at);

CREATE INDEX IF NOT EXISTS idx_station_demand_5min_station_id
    ON mart.station_demand_5min (station_id);
