\echo '01. row counts by pipeline layer for each source file date'
SELECT
    raw_trip.source_file_date,
    COUNT(*) AS raw_row_count,
    COUNT(staged_trip.id) AS staging_row_count,
    COUNT(*) FILTER (WHERE staged_trip.is_valid = TRUE) AS valid_staging_row_count,
    COUNT(*) FILTER (WHERE staged_trip.is_valid = FALSE) AS invalid_staging_row_count
FROM raw.bike_trip_od_5min AS raw_trip
LEFT JOIN staging.bike_trip_od_cleaned AS staged_trip
    ON staged_trip.raw_id = raw_trip.id
GROUP BY raw_trip.source_file_date
ORDER BY raw_trip.source_file_date DESC;

\echo '02. duplicate raw source rows'
SELECT
    source_file_date,
    source_file_name,
    source_row_number,
    COUNT(*) AS duplicate_count
FROM raw.bike_trip_od_5min
GROUP BY source_file_date, source_file_name, source_row_number
HAVING COUNT(*) > 1
ORDER BY source_file_date DESC, duplicate_count DESC;

\echo '03. staging rows with negative passenger counts'
SELECT
    staged_trip.id,
    raw_trip.source_file_date,
    staged_trip.demand_at,
    staged_trip.origin_station_id,
    staged_trip.destination_station_id,
    staged_trip.passenger_count,
    staged_trip.validation_message
FROM staging.bike_trip_od_cleaned AS staged_trip
JOIN raw.bike_trip_od_5min AS raw_trip
    ON raw_trip.id = staged_trip.raw_id
WHERE staged_trip.passenger_count < 0
ORDER BY raw_trip.source_file_date DESC, staged_trip.id
LIMIT 50;

\echo '04. staging rows with null station ID or demand time'
SELECT
    staged_trip.id,
    raw_trip.source_file_date,
    staged_trip.demand_at,
    staged_trip.origin_station_id,
    staged_trip.destination_station_id,
    staged_trip.validation_message
FROM staging.bike_trip_od_cleaned AS staged_trip
JOIN raw.bike_trip_od_5min AS raw_trip
    ON raw_trip.id = staged_trip.raw_id
WHERE staged_trip.origin_station_id IS NULL
   OR staged_trip.destination_station_id IS NULL
   OR staged_trip.demand_at IS NULL
ORDER BY raw_trip.source_file_date DESC, staged_trip.id
LIMIT 50;

\echo '05. staging invalid row summary'
SELECT
    raw_trip.source_file_date,
    staged_trip.validation_message,
    COUNT(*) AS invalid_row_count
FROM staging.bike_trip_od_cleaned AS staged_trip
JOIN raw.bike_trip_od_5min AS raw_trip
    ON raw_trip.id = staged_trip.raw_id
WHERE staged_trip.is_valid = FALSE
GROUP BY raw_trip.source_file_date, staged_trip.validation_message
ORDER BY raw_trip.source_file_date DESC, invalid_row_count DESC;

\echo '06. mart net bike change formula check'
SELECT
    station_id,
    station_name,
    demand_at,
    rental_count,
    return_count,
    net_bike_change
FROM mart.station_demand_5min
WHERE net_bike_change <> return_count - rental_count
ORDER BY demand_at DESC, station_id
LIMIT 50;

\echo '07. staging and mart rental/return aggregate comparison'
WITH staging_totals AS (
    SELECT
        raw_trip.source_file_date,
        COALESCE(SUM(
            CASE WHEN staged_trip.aggregation_type = 'departure'
                THEN staged_trip.passenger_count ELSE 0 END
        ), 0) AS staging_rental_count,
        COALESCE(SUM(
            CASE WHEN staged_trip.aggregation_type = 'arrival'
                THEN staged_trip.passenger_count ELSE 0 END
        ), 0) AS staging_return_count
    FROM staging.bike_trip_od_cleaned AS staged_trip
    JOIN raw.bike_trip_od_5min AS raw_trip
        ON raw_trip.id = staged_trip.raw_id
    WHERE staged_trip.is_valid = TRUE
    GROUP BY raw_trip.source_file_date
),
mart_totals AS (
    SELECT
        demand_at::DATE AS source_file_date,
        SUM(rental_count) AS mart_rental_count,
        SUM(return_count) AS mart_return_count
    FROM mart.station_demand_5min
    GROUP BY demand_at::DATE
)
SELECT
    staging_totals.source_file_date,
    staging_totals.staging_rental_count,
    mart_totals.mart_rental_count,
    staging_totals.staging_return_count,
    mart_totals.mart_return_count,
    staging_totals.staging_rental_count - COALESCE(mart_totals.mart_rental_count, 0)
        AS rental_count_gap,
    staging_totals.staging_return_count - COALESCE(mart_totals.mart_return_count, 0)
        AS return_count_gap
FROM staging_totals
LEFT JOIN mart_totals
    ON mart_totals.source_file_date = staging_totals.source_file_date
ORDER BY staging_totals.source_file_date DESC;
