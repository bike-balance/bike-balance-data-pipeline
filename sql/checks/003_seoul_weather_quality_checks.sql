\echo '01. weather row counts by pipeline layer and date'
SELECT
    raw_weather.source_date,
    COUNT(*) AS raw_row_count,
    COUNT(staged_weather.id) AS staging_row_count,
    COUNT(*) FILTER (WHERE staged_weather.is_valid = TRUE) AS valid_row_count,
    COUNT(*) FILTER (WHERE staged_weather.is_valid = FALSE) AS invalid_row_count
FROM raw.seoul_weather_hourly AS raw_weather
LEFT JOIN staging.seoul_weather_hourly_cleaned AS staged_weather
    ON staged_weather.raw_id = raw_weather.id
GROUP BY raw_weather.source_date
ORDER BY raw_weather.source_date DESC;

\echo '02. duplicate source observations'
SELECT
    weather_station_id_raw,
    weather_at_raw,
    COUNT(*) AS duplicate_count
FROM raw.seoul_weather_hourly
GROUP BY weather_station_id_raw, weather_at_raw
HAVING COUNT(*) > 1
ORDER BY duplicate_count DESC, weather_at_raw DESC;

\echo '03. missing hourly mart timestamps'
WITH station_bounds AS (
    SELECT
        weather_station_id,
        MIN(weather_at) AS min_weather_at,
        MAX(weather_at) AS max_weather_at
    FROM mart.seoul_weather_hourly
    GROUP BY weather_station_id
),
expected_hours AS (
    SELECT
        station_bounds.weather_station_id,
        GENERATE_SERIES(
            station_bounds.min_weather_at,
            station_bounds.max_weather_at,
            INTERVAL '1 hour'
        ) AS weather_at
    FROM station_bounds
)
SELECT
    expected_hours.weather_station_id,
    expected_hours.weather_at
FROM expected_hours
LEFT JOIN mart.seoul_weather_hourly AS mart_weather
    ON mart_weather.weather_station_id = expected_hours.weather_station_id
   AND mart_weather.weather_at = expected_hours.weather_at
WHERE mart_weather.weather_at IS NULL
ORDER BY expected_hours.weather_at DESC;

\echo '04. invalid staging rows'
SELECT
    raw_weather.source_date,
    staged_weather.weather_at,
    staged_weather.weather_station_id,
    staged_weather.validation_message
FROM staging.seoul_weather_hourly_cleaned AS staged_weather
JOIN raw.seoul_weather_hourly AS raw_weather
    ON raw_weather.id = staged_weather.raw_id
WHERE staged_weather.is_valid = FALSE
ORDER BY raw_weather.source_date DESC, staged_weather.weather_at;

\echo '05. out-of-range mart weather values'
SELECT
    weather_at,
    weather_station_id,
    precipitation_mm,
    humidity_pct,
    wind_speed_mps,
    snowfall_cm
FROM mart.seoul_weather_hourly
WHERE precipitation_mm < 0
   OR humidity_pct NOT BETWEEN 0 AND 100
   OR wind_speed_mps < 0
   OR snowfall_cm < 0
ORDER BY weather_at DESC;
