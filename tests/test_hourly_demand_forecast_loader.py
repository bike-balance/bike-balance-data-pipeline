from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy.exc import SQLAlchemyError

from src.loaders.hourly_demand_forecast_loader import (
    upsert_hourly_demand_forecasts,
)


class HourlyDemandForecastLoaderTest(unittest.TestCase):
    @patch("src.loaders.hourly_demand_forecast_loader.create_engine")
    def test_returns_zero_without_connecting_for_empty_input(
        self,
        create_engine_mock: MagicMock,
    ) -> None:
        result = upsert_hourly_demand_forecasts("postgresql://unused", [])

        self.assertEqual(result, 0)
        create_engine_mock.assert_not_called()

    @patch("src.loaders.hourly_demand_forecast_loader.create_engine")
    def test_wraps_database_failure_with_clear_message(
        self,
        create_engine_mock: MagicMock,
    ) -> None:
        engine = create_engine_mock.return_value
        engine.begin.side_effect = SQLAlchemyError("database unavailable")

        with self.assertRaisesRegex(
            RuntimeError,
            "Failed to upsert hourly station demand forecasts",
        ):
            upsert_hourly_demand_forecasts(
                "postgresql://unavailable",
                [{"station_id": "ST-001"}],
            )

        engine.dispose.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
