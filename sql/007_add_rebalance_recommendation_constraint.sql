DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'uq_station_rebalance_recommendation_forecast'
    ) THEN
        ALTER TABLE prediction.station_rebalance_recommendation
            ADD CONSTRAINT uq_station_rebalance_recommendation_forecast UNIQUE (forecast_id);
    END IF;
END $$;
