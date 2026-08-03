CREATE TABLE IF NOT EXISTS raw.seoul_weather_forecast_snapshot (
    id BIGSERIAL PRIMARY KEY,
    requested_forecast_issued_at TIMESTAMP NOT NULL,
    source_row_number INTEGER NOT NULL,
    source_forecast_key VARCHAR(200) NOT NULL,
    base_date_raw VARCHAR(20),
    base_time_raw VARCHAR(20),
    forecast_date_raw VARCHAR(20),
    forecast_time_raw VARCHAR(20),
    grid_x_raw VARCHAR(20),
    grid_y_raw VARCHAR(20),
    category_raw VARCHAR(20),
    forecast_value_raw VARCHAR(100),
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_seoul_weather_forecast_source UNIQUE (source_forecast_key)
);

CREATE INDEX IF NOT EXISTS idx_raw_weather_forecast_issue
    ON raw.seoul_weather_forecast_snapshot (requested_forecast_issued_at);

CREATE INDEX IF NOT EXISTS idx_raw_weather_forecast_target
    ON raw.seoul_weather_forecast_snapshot (
        forecast_date_raw,
        forecast_time_raw
    );

CREATE TABLE IF NOT EXISTS staging.seoul_weather_forecast_cleaned (
    id BIGSERIAL PRIMARY KEY,
    raw_id BIGINT NOT NULL UNIQUE
        REFERENCES raw.seoul_weather_forecast_snapshot (id),
    forecast_issued_at TIMESTAMP,
    forecast_at TIMESTAMP,
    grid_x INTEGER,
    grid_y INTEGER,
    category VARCHAR(20),
    numeric_value DOUBLE PRECISION,
    normalized_value_text VARCHAR(100),
    is_valid BOOLEAN NOT NULL DEFAULT TRUE,
    validation_message TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_staging_weather_forecast_issue_target
    ON staging.seoul_weather_forecast_cleaned (
        forecast_issued_at,
        forecast_at
    );

CREATE INDEX IF NOT EXISTS idx_staging_weather_forecast_valid
    ON staging.seoul_weather_forecast_cleaned (is_valid);

CREATE TABLE IF NOT EXISTS mart.seoul_weather_forecast_hourly (
    forecast_issued_at TIMESTAMP NOT NULL,
    forecast_at TIMESTAMP NOT NULL,
    grid_x INTEGER NOT NULL,
    grid_y INTEGER NOT NULL,
    temperature_c DOUBLE PRECISION,
    precipitation_mm DOUBLE PRECISION CHECK (
        precipitation_mm IS NULL OR precipitation_mm >= 0
    ),
    precipitation_value_raw VARCHAR(100),
    precipitation_probability_pct DOUBLE PRECISION CHECK (
        precipitation_probability_pct IS NULL
        OR precipitation_probability_pct BETWEEN 0 AND 100
    ),
    humidity_pct DOUBLE PRECISION CHECK (
        humidity_pct IS NULL OR humidity_pct BETWEEN 0 AND 100
    ),
    wind_speed_mps DOUBLE PRECISION CHECK (
        wind_speed_mps IS NULL OR wind_speed_mps >= 0
    ),
    wind_speed_value_raw VARCHAR(100),
    snowfall_cm DOUBLE PRECISION CHECK (
        snowfall_cm IS NULL OR snowfall_cm >= 0
    ),
    snowfall_value_raw VARCHAR(100),
    sky_condition_code VARCHAR(20),
    precipitation_type_code VARCHAR(20),
    source_category_count INTEGER NOT NULL CHECK (source_category_count > 0),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_seoul_weather_forecast_hourly PRIMARY KEY (
        grid_x,
        grid_y,
        forecast_issued_at,
        forecast_at
    ),
    CONSTRAINT ck_weather_forecast_time_order CHECK (
        forecast_at > forecast_issued_at
    )
);

CREATE INDEX IF NOT EXISTS idx_mart_weather_forecast_target_issue
    ON mart.seoul_weather_forecast_hourly (
        forecast_at,
        forecast_issued_at DESC
    );

CREATE INDEX IF NOT EXISTS idx_mart_weather_forecast_issue
    ON mart.seoul_weather_forecast_hourly (forecast_issued_at DESC);
