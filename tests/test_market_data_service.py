# EquiPilot AI - Market Data Service Tests

import asyncio
import json
import os
from unittest.mock import MagicMock, patch

import pytest


class TestMarketDataService:
    """Tests for MarketDataService core functionality."""

    def test_service_module_exists(self):
        """Test that the service module can be imported."""
        try:
            import importlib.util

            spec = importlib.util.spec_from_file_location(
                "test_market_data_service",
                os.path.join(
                    os.path.dirname(__file__), "..", "backend", "services", "market_data_service.py"
                ),
            )
            assert spec is not None
        except Exception as e:
            pytest.fail(f"Service module import failed: {e}")

    def test_schema_direct_instantiation(self):
        from backend.schemas.market_data import MarketDataToolResponse

        data = MarketDataToolResponse(
            ticker="RELIANCE.NS",
            company_name="Reliance Industries Limited",
            current_price=2500.0,
            previous_close=2450.0,
            market_cap=1500000000000,
            pe_ratio=25.0,
            volume=1000000,
            fifty_two_week_high=2800.0,
            fifty_two_week_low=2000.0,
            sector="Energy",
            industry="Oil & Gas",
        )

        assert data.ticker == "RELIANCE.NS"
        assert data.company_name == "Reliance Industries Limited"
        assert data.current_price == 2500.0

    def test_schema_handles_none_values(self):
        from backend.schemas.market_data import MarketDataToolResponse

        data = MarketDataToolResponse(ticker="TEST.NS")

        assert data.ticker == "TEST.NS"
        assert data.company_name is None
        assert data.current_price is None
        assert data.previous_close is None

    def test_schema_ticker_normalization(self):
        from backend.schemas.market_data import MarketDataToolResponse

        data = MarketDataToolResponse(ticker="  infy.ns  ")
        assert data.ticker == "INFY.NS"

    def test_schema_ticker_validation(self):
        from backend.schemas.market_data import MarketDataToolResponse

        with pytest.raises(ValueError):
            MarketDataToolResponse(ticker="")

    def test_schema_negative_price_rejected(self):
        from backend.schemas.market_data import MarketDataToolResponse

        with pytest.raises(ValueError):
            MarketDataToolResponse(ticker="TEST.NS", current_price=-100.0)

    def test_schema_negative_market_cap_rejected(self):
        from backend.schemas.market_data import MarketDataToolResponse

        with pytest.raises(ValueError):
            MarketDataToolResponse(ticker="TEST.NS", market_cap=-1000000)

    def test_schema_negative_pe_ratio_rejected(self):
        from backend.schemas.market_data import MarketDataToolResponse

        with pytest.raises(ValueError):
            MarketDataToolResponse(ticker="TEST.NS", pe_ratio=-5.0)


class TestMarketDataServiceExceptions:
    """Tests for MarketDataService exception classes."""

    def test_exception_hierarchy(self):
        from backend.services.market_data_service import (
            DataUnavailableError,
            InvalidTickerError,
            MarketDataServiceError,
            NetworkError,
            RateLimitError,
        )

        # All should inherit from MarketDataServiceError
        assert issubclass(InvalidTickerError, MarketDataServiceError)
        assert issubclass(NetworkError, MarketDataServiceError)
        assert issubclass(DataUnavailableError, MarketDataServiceError)
        assert issubclass(RateLimitError, MarketDataServiceError)

        # RateLimitError should also be a NetworkError
        assert issubclass(RateLimitError, NetworkError)

    def test_invalid_ticker_error_instantiation(self):
        from backend.services.market_data_service import InvalidTickerError

        error = InvalidTickerError("Invalid ticker: TEST")
        assert str(error) == "Invalid ticker: TEST"

    def test_network_error_instantiation(self):
        from backend.services.market_data_service import NetworkError

        error = NetworkError("Network failure")
        assert str(error) == "Network failure"

    def test_data_unavailable_error_instantiation(self):
        from backend.services.market_data_service import DataUnavailableError

        error = DataUnavailableError("No data available")
        assert str(error) == "No data available"

    def test_rate_limit_error_instantiation(self):
        from backend.services.market_data_service import RateLimitError

        error = RateLimitError("Rate limit exceeded")
        assert str(error) == "Rate limit exceeded"


class TestMarketDataServiceLogic:
    """Tests for MarketDataService business logic (mocked)."""

    @pytest.mark.asyncio
    async def test_empty_ticker_raises_invalid_ticker_error(self):
        from backend.services.market_data_service import InvalidTickerError, MarketDataService

        service = MarketDataService()

        with pytest.raises(InvalidTickerError, match="cannot be empty"):
            await service.get_stock_info("")

    @pytest.mark.asyncio
    async def test_whitespace_ticker_raises_invalid_ticker_error(self):
        from backend.services.market_data_service import InvalidTickerError, MarketDataService

        service = MarketDataService()

        with pytest.raises(InvalidTickerError, match="cannot be empty"):
            await service.get_stock_info("   ")

    @pytest.mark.asyncio
    async def test_ticker_normalization(self):
        from backend.schemas.market_data import MarketDataToolResponse
        from backend.services.market_data_service import MarketDataService

        service = MarketDataService()

        # Mock the internal fetch to return a valid response
        with patch.object(service, "_fetch_yfinance_data") as mock_fetch:
            mock_fetch.return_value = MarketDataToolResponse(
                ticker="INFY.NS",
                company_name="Infosys Limited",
                current_price=1500.0,
            )

            result = await service.get_stock_info("  infy.ns  ")
            assert result.ticker == "INFY.NS"
            mock_fetch.assert_called_once_with("INFY.NS")

    @pytest.mark.asyncio
    async def test_cache_hit_returns_cached_data(self):
        from backend.schemas.market_data import MarketDataToolResponse
        from backend.services.market_data_service import MarketDataService

        service = MarketDataService()

        # Pre-populate cache
        cached_response = MarketDataToolResponse(
            ticker="TCS.NS",
            company_name="Tata Consultancy Services",
            current_price=3500.0,
        )
        service._cache["TCS.NS"] = cached_response

        result = await service.get_stock_info("TCS.NS")
        assert result.ticker == "TCS.NS"
        assert result.current_price == 3500.0

    @pytest.mark.asyncio
    async def test_cache_expiry_triggers_refetch(self):
        from backend.schemas.market_data import MarketDataToolResponse
        from backend.services.market_data_service import MarketDataService

        service = MarketDataService()
        service._cache_ttl_seconds = 1  # Very short TTL

        # Pre-populate cache with old data
        cached_response = MarketDataToolResponse(
            ticker="TCS.NS",
            company_name="Old Name",
            current_price=1000.0,
        )
        service._cache["TCS.NS"] = cached_response

        # Mock the internal fetch
        with patch.object(service, "_fetch_yfinance_data") as mock_fetch:
            mock_fetch.return_value = MarketDataToolResponse(
                ticker="TCS.NS",
                company_name="New Name",
                current_price=3500.0,
            )

            # Wait for cache to expire
            await asyncio.sleep(1.1)

            result = await service.get_stock_info("TCS.NS")
            assert result.company_name == "New Name"
            assert result.current_price == 3500.0
            mock_fetch.assert_called_once_with("TCS.NS")


class TestMarketDataServiceYFinanceIntegration:
    """Tests for _fetch_yfinance_data method with mocked yfinance."""

    def test_fetch_yfinance_data_success(self):
        import backend.services.market_data_service as mds_module

        service = mds_module.MarketDataService()
        mock_ticker = MagicMock()
        mock_ticker.info = {
            "symbol": "RELIANCE.NS",
            "longName": "Reliance Industries Limited",
            "currentPrice": 2500.0,
            "previousClose": 2450.0,
            "marketCap": 1500000000000,
            "trailingPE": 25.0,
            "volume": 1000000,
            "fiftyTwoWeekHigh": 2800.0,
            "fiftyTwoWeekLow": 2000.0,
            "sector": "Energy",
            "industry": "Oil & Gas",
        }

        with patch("backend.services.market_data_service.yf.Ticker", return_value=mock_ticker):
            result = service._fetch_yfinance_data("RELIANCE.NS")

            assert result.ticker == "RELIANCE.NS"
            assert result.company_name == "Reliance Industries Limited"
            assert result.current_price == 2500.0
            assert result.market_cap == 1500000000000
            assert result.pe_ratio == 25.0

    def test_fetch_yfinance_data_invalid_ticker(self):
        import backend.services.market_data_service as mds_module

        service = mds_module.MarketDataService()
        mock_ticker = MagicMock()
        mock_ticker.info = {}

        with (
            patch("backend.services.market_data_service.yf.Ticker", return_value=mock_ticker),
            pytest.raises(mds_module.InvalidTickerError, match="Invalid ticker symbol"),
        ):
            service._fetch_yfinance_data("INVALID.NS")

    def test_fetch_yfinance_data_no_price_no_name(self):
        import backend.services.market_data_service as mds_module

        service = mds_module.MarketDataService()
        mock_ticker = MagicMock()
        mock_ticker.info = {"symbol": "TEST.NS"}

        with (
            patch("backend.services.market_data_service.yf.Ticker", return_value=mock_ticker),
            pytest.raises(mds_module.DataUnavailableError, match="No market data available"),
        ):
            service._fetch_yfinance_data("TEST.NS")

    def test_fetch_yfinance_data_uses_regularMarketPrice_fallback(self):
        import backend.services.market_data_service as mds_module

        service = mds_module.MarketDataService()
        mock_ticker = MagicMock()
        mock_ticker.info = {
            "symbol": "TEST.NS",
            "regularMarketPrice": 1500.0,
        }

        with patch("backend.services.market_data_service.yf.Ticker", return_value=mock_ticker):
            result = service._fetch_yfinance_data("TEST.NS")

            assert result.current_price == 1500.0

    def test_fetch_yfinance_data_json_decode_error_rate_limit(self):
        import backend.services.market_data_service as mds_module

        service = mds_module.MarketDataService()
        mock_ticker = MagicMock()
        type(mock_ticker).info = property(
            lambda _self: (_ for _ in ()).throw(json.JSONDecodeError("Expecting value", "", 0))
        )

        with (
            patch("backend.services.market_data_service.yf.Ticker", return_value=mock_ticker),
            pytest.raises(mds_module.RateLimitError, match="rate limit"),
        ):
            service._fetch_yfinance_data("TEST.NS")

    def test_fetch_yfinance_data_network_error_on_timeout(self):
        import backend.services.market_data_service as mds_module

        service = mds_module.MarketDataService()
        mock_ticker = MagicMock()
        type(mock_ticker).info = property(
            lambda _self: (_ for _ in ()).throw(TimeoutError("Connection timed out"))
        )

        with (
            patch("backend.services.market_data_service.yf.Ticker", return_value=mock_ticker),
            pytest.raises(mds_module.NetworkError, match="Network error fetching"),
        ):
            service._fetch_yfinance_data("TEST.NS")

    def test_fetch_yfinance_data_missing_optional_fields(self):
        import backend.services.market_data_service as mds_module

        service = mds_module.MarketDataService()
        mock_ticker = MagicMock()
        mock_ticker.info = {
            "symbol": "TEST.NS",
            "longName": "Test Company",
            "currentPrice": 100.0,
        }

        with patch("backend.services.market_data_service.yf.Ticker", return_value=mock_ticker):
            result = service._fetch_yfinance_data("TEST.NS")

            assert result.ticker == "TEST.NS"
            assert result.company_name == "Test Company"
            assert result.current_price == 100.0
            assert result.market_cap is None
            assert result.pe_ratio is None
            assert result.volume is None
            assert result.fifty_two_week_high is None
            assert result.fifty_two_week_low is None
            assert result.sector is None
            assert result.industry is None
