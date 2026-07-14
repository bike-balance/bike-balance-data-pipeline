\echo '01. row counts by pipeline layer'
SELECT
    'raw.bike_station_status' AS table_name,
    COUNT(*) AS row_count,
    MAX(collected_at) AS latest_collected_at
FROM raw.bike_station_status
UNION ALL
SELECT
    'staging.bike_station_status_cleaned' AS table_name,
    COUNT(*) AS row_count,
    MAX(collected_at) AS latest_collected_at
FROM staging.bike_station_status_cleaned
UNION ALL
SELECT
    'mart.latest_station_status' AS table_name,
    COUNT(*) AS row_count,
    MAX(collected_at) AS latest_collected_at
FROM mart.latest_station_status;

\echo '02. latest raw rows with missing key values'
WITH latest_raw AS (
    SELECT *
    FROM raw.bike_station_status
    WHERE collected_at = (
        SELECT MAX(collected_at)
        FROM raw.bike_station_status
    )
)
SELECT
    id,
    collected_at,
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    rack_rate,
    latitude,
    longitude
FROM latest_raw
WHERE station_id IS NULL
   OR station_id = ''
   OR station_name IS NULL
   OR station_name = ''
   OR latitude IS NULL
   OR longitude IS NULL
LIMIT 50;

\echo '03. latest raw rows with invalid numeric values'
WITH latest_raw AS (
    SELECT *
    FROM raw.bike_station_status
    WHERE collected_at = (
        SELECT MAX(collected_at)
        FROM raw.bike_station_status
    )
)
SELECT
    id,
    collected_at,
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    rack_rate,
    latitude,
    longitude
FROM latest_raw
WHERE parking_bike_count < 0
   OR rack_count < 0
   OR rack_rate < 0
   OR latitude NOT BETWEEN -90 AND 90
   OR longitude NOT BETWEEN -180 AND 180
LIMIT 50;

\echo '04. staging invalid row summary'
SELECT
    validation_message,
    COUNT(*) AS invalid_count
FROM staging.bike_station_status_cleaned
WHERE is_valid = FALSE
GROUP BY validation_message
ORDER BY invalid_count DESC, validation_message;

\echo '05. latest staging invalid rows'
WITH latest_staging AS (
    SELECT *
    FROM staging.bike_station_status_cleaned
    WHERE collected_at = (
        SELECT MAX(collected_at)
        FROM staging.bike_station_status_cleaned
    )
)
SELECT
    id,
    raw_id,
    collected_at,
    station_id,
    station_name,
    validation_message
FROM latest_staging
WHERE is_valid = FALSE
ORDER BY id
LIMIT 50;

\echo '06. latest raw rows not moved to staging'
WITH latest_raw AS (
    SELECT *
    FROM raw.bike_station_status
    WHERE collected_at = (
        SELECT MAX(collected_at)
        FROM raw.bike_station_status
    )
)
SELECT
    raw_status.id,
    raw_status.collected_at,
    raw_status.station_id,
    raw_status.station_name
FROM latest_raw AS raw_status
LEFT JOIN staging.bike_station_status_cleaned AS staged_status
    ON staged_status.raw_id = raw_status.id
WHERE staged_status.id IS NULL
ORDER BY raw_status.id
LIMIT 50;

\echo '07. duplicate station rows in latest raw batch'
WITH latest_raw AS (
    SELECT *
    FROM raw.bike_station_status
    WHERE collected_at = (
        SELECT MAX(collected_at)
        FROM raw.bike_station_status
    )
)
SELECT
    collected_at,
    station_id,
    COUNT(*) AS duplicate_count
FROM latest_raw
WHERE station_id IS NOT NULL
  AND station_id <> ''
GROUP BY collected_at, station_id
HAVING COUNT(*) > 1
ORDER BY duplicate_count DESC, station_id
LIMIT 50;

\echo '08. mart rows older than latest valid staging batch'
WITH latest_valid_staging AS (
    SELECT MAX(collected_at) AS latest_collected_at
    FROM staging.bike_station_status_cleaned
    WHERE is_valid = TRUE
)
SELECT
    mart_status.station_id,
    mart_status.station_name,
    mart_status.collected_at,
    latest_valid_staging.latest_collected_at
FROM mart.latest_station_status AS mart_status
CROSS JOIN latest_valid_staging
WHERE latest_valid_staging.latest_collected_at IS NOT NULL
  AND mart_status.collected_at < latest_valid_staging.latest_collected_at
ORDER BY mart_status.collected_at, mart_status.station_id
LIMIT 50;

\echo '09. latest valid staging distinct station count vs mart row count'
WITH latest_valid_staging AS (
    SELECT *
    FROM staging.bike_station_status_cleaned
    WHERE is_valid = TRUE
      AND collected_at = (
          SELECT MAX(collected_at)
          FROM staging.bike_station_status_cleaned
          WHERE is_valid = TRUE
      )
),
staging_count AS (
    SELECT COUNT(DISTINCT station_id) AS station_count
    FROM latest_valid_staging
),
mart_count AS (
    SELECT COUNT(*) AS station_count
    FROM mart.latest_station_status
)
SELECT
    staging_count.station_count AS latest_valid_staging_station_count,
    mart_count.station_count AS mart_station_count,
    staging_count.station_count - mart_count.station_count AS count_gap
FROM staging_count
CROSS JOIN mart_count;
