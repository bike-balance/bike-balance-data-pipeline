CREATE TABLE IF NOT EXISTS prediction.station_demand_forecast (
    id BIGSERIAL PRIMARY KEY,
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    forecast_target_at TIMESTAMP NOT NULL,
    forecast_created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    prediction_horizon_minutes INTEGER NOT NULL CHECK (prediction_horizon_minutes > 0),
    predicted_parking_bike_count NUMERIC(8, 2) CHECK (
        predicted_parking_bike_count IS NULL
        OR predicted_parking_bike_count >= 0
    ),
    predicted_rack_rate NUMERIC(5, 2) CHECK (
        predicted_rack_rate IS NULL
        OR predicted_rack_rate >= 0
    ),
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50) NOT NULL,
    source_collected_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_station_demand_forecast UNIQUE (
        station_id,
        forecast_target_at,
        model_name,
        model_version
    )
);

CREATE INDEX IF NOT EXISTS idx_station_demand_forecast_station_id
    ON prediction.station_demand_forecast (station_id);

CREATE INDEX IF NOT EXISTS idx_station_demand_forecast_target_at
    ON prediction.station_demand_forecast (forecast_target_at);

CREATE INDEX IF NOT EXISTS idx_station_demand_forecast_created_at
    ON prediction.station_demand_forecast (forecast_created_at);

CREATE TABLE IF NOT EXISTS prediction.station_rebalance_recommendation (
    id BIGSERIAL PRIMARY KEY,
    forecast_id BIGINT REFERENCES prediction.station_demand_forecast (id),
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    recommendation_type VARCHAR(20) NOT NULL CHECK (
        recommendation_type IN ('ADD_BIKES', 'REMOVE_BIKES', 'HOLD')
    ),
    recommended_bike_count INTEGER CHECK (
        recommended_bike_count IS NULL
        OR recommended_bike_count >= 0
    ),
    reason TEXT,
    forecast_target_at TIMESTAMP NOT NULL,
    recommendation_created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_station_rebalance_recommendation_forecast UNIQUE (forecast_id)
);

CREATE INDEX IF NOT EXISTS idx_station_rebalance_recommendation_station_id
    ON prediction.station_rebalance_recommendation (station_id);

CREATE INDEX IF NOT EXISTS idx_station_rebalance_recommendation_target_at
    ON prediction.station_rebalance_recommendation (forecast_target_at);

CREATE INDEX IF NOT EXISTS idx_station_rebalance_recommendation_created_at
    ON prediction.station_rebalance_recommendation (recommendation_created_at);
