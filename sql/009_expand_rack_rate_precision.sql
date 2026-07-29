ALTER TABLE raw.bike_station_status
    ALTER COLUMN rack_rate TYPE NUMERIC(7, 2);

ALTER TABLE staging.bike_station_status_cleaned
    ALTER COLUMN rack_rate TYPE NUMERIC(7, 2);

ALTER TABLE mart.latest_station_status
    ALTER COLUMN rack_rate TYPE NUMERIC(7, 2);

ALTER TABLE prediction.station_demand_forecast
    ALTER COLUMN predicted_rack_rate TYPE NUMERIC(7, 2);
