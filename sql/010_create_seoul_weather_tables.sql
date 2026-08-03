CREATE TABLE IF NOT EXISTS raw.seoul_weather_hourly (
    id BIGSERIAL PRIMARY KEY,
    source_date DATE NOT NULL,
    source_row_number INTEGER NOT NULL,
    source_observation_key VARCHAR(100) NOT NULL,
    weather_at_raw VARCHAR(30),
    weather_station_id_raw VARCHAR(20),
    weather_station_name_raw VARCHAR(100),
    temperature_c_raw VARCHAR(30),
    precipitation_mm_raw VARCHAR(30),
    humidity_pct_raw VARCHAR(30),
    wind_speed_mps_raw VARCHAR(30),
    snowfall_cm_raw VARCHAR(30),
    weather_condition_raw VARCHAR(100),
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_seoul_weather_source_observation UNIQUE (source_observation_key)
);

CREATE INDEX IF NOT EXISTS idx_raw_seoul_weather_source_date
    ON raw.seoul_weather_hourly (source_date);

CREATE INDEX IF NOT EXISTS idx_raw_seoul_weather_station_time
    ON raw.seoul_weather_hourly (weather_station_id_raw, weather_at_raw);

CREATE TABLE IF NOT EXISTS staging.seoul_weather_hourly_cleaned (
    id BIGSERIAL PRIMARY KEY,
    raw_id BIGINT NOT NULL UNIQUE REFERENCES raw.seoul_weather_hourly (id),
    weather_at TIMESTAMP,
    weather_station_id VARCHAR(20),
    weather_station_name VARCHAR(100),
    temperature_c DOUBLE PRECISION,
    precipitation_mm DOUBLE PRECISION,
    humidity_pct DOUBLE PRECISION,
    wind_speed_mps DOUBLE PRECISION,
    snowfall_cm DOUBLE PRECISION,
    weather_condition VARCHAR(100),
    is_valid BOOLEAN NOT NULL DEFAULT TRUE,
    validation_message TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_staging_seoul_weather_time
    ON staging.seoul_weather_hourly_cleaned (weather_at);

CREATE INDEX IF NOT EXISTS idx_staging_seoul_weather_valid
    ON staging.seoul_weather_hourly_cleaned (is_valid);

CREATE TABLE IF NOT EXISTS mart.seoul_weather_hourly (
    weather_at TIMESTAMP NOT NULL,
    weather_station_id VARCHAR(20) NOT NULL,
    temperature_c DOUBLE PRECISION,
    precipitation_mm DOUBLE PRECISION CHECK (
        precipitation_mm IS NULL OR precipitation_mm >= 0
    ),
    humidity_pct DOUBLE PRECISION CHECK (
        humidity_pct IS NULL OR humidity_pct BETWEEN 0 AND 100
    ),
    wind_speed_mps DOUBLE PRECISION CHECK (
        wind_speed_mps IS NULL OR wind_speed_mps >= 0
    ),
    snowfall_cm DOUBLE PRECISION CHECK (
        snowfall_cm IS NULL OR snowfall_cm >= 0
    ),
    weather_condition VARCHAR(100),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_seoul_weather_hourly PRIMARY KEY (
        weather_station_id,
        weather_at
    )
);

CREATE INDEX IF NOT EXISTS idx_mart_seoul_weather_time
    ON mart.seoul_weather_hourly (weather_at);
