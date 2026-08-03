SELECT
    forecast_issued_at,
    COUNT(*) AS forecast_hour_count,
    MIN(forecast_at) AS first_forecast_at,
    MAX(forecast_at) AS last_forecast_at
FROM mart.seoul_weather_forecast_hourly
GROUP BY forecast_issued_at
ORDER BY forecast_issued_at DESC;

SELECT
    grid_x,
    grid_y,
    forecast_issued_at,
    forecast_at,
    COUNT(*) AS duplicate_count
FROM mart.seoul_weather_forecast_hourly
GROUP BY grid_x, grid_y, forecast_issued_at, forecast_at
HAVING COUNT(*) > 1;

SELECT COUNT(*) AS invalid_staging_rows
FROM staging.seoul_weather_forecast_cleaned
WHERE is_valid = FALSE;

SELECT COUNT(*) AS invalid_time_order_rows
FROM mart.seoul_weather_forecast_hourly
WHERE forecast_at <= forecast_issued_at;

SELECT COUNT(*) AS out_of_range_rows
FROM mart.seoul_weather_forecast_hourly
WHERE precipitation_mm < 0
   OR precipitation_probability_pct NOT BETWEEN 0 AND 100
   OR humidity_pct NOT BETWEEN 0 AND 100
   OR wind_speed_mps < 0
   OR snowfall_cm < 0;

SELECT COUNT(*) AS invented_zero_amount_rows
FROM mart.seoul_weather_forecast_hourly
WHERE (precipitation_value_raw IS NULL AND precipitation_mm IS NOT NULL)
   OR (snowfall_value_raw IS NULL AND snowfall_cm IS NOT NULL);
