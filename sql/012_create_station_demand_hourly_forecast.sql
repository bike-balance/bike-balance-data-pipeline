CREATE TABLE IF NOT EXISTS prediction.station_demand_hourly_forecast (
    id BIGSERIAL PRIMARY KEY,
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    prediction_issued_at TIMESTAMP NOT NULL,
    forecast_at TIMESTAMP NOT NULL,
    prediction_horizon_minutes INTEGER NOT NULL CHECK (
        prediction_horizon_minutes > 0
    ),
    predicted_rental_count NUMERIC(10, 2) CHECK (
        predicted_rental_count IS NULL
        OR predicted_rental_count >= 0
    ),
    predicted_return_count NUMERIC(10, 2) CHECK (
        predicted_return_count IS NULL
        OR predicted_return_count >= 0
    ),
    predicted_net_bike_change NUMERIC(10, 2)
        GENERATED ALWAYS AS (
            predicted_return_count - predicted_rental_count
        ) STORED,
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50) NOT NULL,
    model_scope VARCHAR(40) NOT NULL CHECK (
        model_scope IN ('ALL_KNOWN_STATIONS', 'TOP_200_STATIONS')
    ),
    prediction_status VARCHAR(40) NOT NULL CHECK (
        prediction_status IN (
            'PREDICTED_PROFILE',
            'PREDICTED_FORECAST',
            'FALLBACK_PROFILE',
            'FALLBACK_SAME_WEEK',
            'UNAVAILABLE_NEW_STATION',
            'UNAVAILABLE_SOURCE_DELAY'
        )
    ),
    status_reason TEXT,
    training_data_end_at TIMESTAMP,
    weather_forecast_issued_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_station_demand_hourly_forecast_time_order CHECK (
        forecast_at > prediction_issued_at
    ),
    CONSTRAINT ck_station_demand_hourly_forecast_values_by_status CHECK (
        (
            prediction_status IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND predicted_rental_count IS NULL
            AND predicted_return_count IS NULL
        )
        OR
        (
            prediction_status NOT IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND predicted_rental_count IS NOT NULL
            AND predicted_return_count IS NOT NULL
        )
    ),
    CONSTRAINT uq_station_demand_hourly_forecast UNIQUE (
        station_id,
        prediction_issued_at,
        forecast_at
    )
);

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_station_target
    ON prediction.station_demand_hourly_forecast (
        station_id,
        forecast_at DESC
    );

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_issue_target
    ON prediction.station_demand_hourly_forecast (
        prediction_issued_at DESC,
        forecast_at
    );

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_status
    ON prediction.station_demand_hourly_forecast (prediction_status);
