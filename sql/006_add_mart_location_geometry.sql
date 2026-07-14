ALTER TABLE mart.latest_station_status
    ADD COLUMN IF NOT EXISTS location GEOMETRY(Point, 4326)
    GENERATED ALWAYS AS (
        CASE
            WHEN longitude IS NOT NULL AND latitude IS NOT NULL
                THEN ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
            ELSE NULL
        END
    ) STORED;

CREATE INDEX IF NOT EXISTS idx_latest_station_status_location
    ON mart.latest_station_status
    USING GIST (location);
