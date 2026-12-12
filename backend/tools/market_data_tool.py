# EquiPilot AI - Market Data Tool
# Standalone tool for fetching stock information

from typing import Any

from backend.services.market_data_service import (
    DataUnavailableError,
    InvalidTickerError,
    MarketDataServiceError,
    NetworkError,
    RateLimitError,
    market_data_service,
)
from backend.utils.logger import get_logger
from backend.utils.resilience import (
    CircuitBreaker,
    CircuitBreakerOpenError,
    RetryPolicy,
    bounded_retry,
)

logger = get_logger(__name__)

# Circuit breaker for the yfinance market-data source. Trips after repeated
# failures and fails fast while open, protecting the workflow from cascading
# external-source outages.
_market_data_breaker = CircuitBreaker("yfinance_market_data")

# Retry policy for transient network/rate-limit failures. Invalid tickers and
# data-unavailable errors are not retryable (handled by the service).
_market_data_retry_policy = RetryPolicy(
    max_attempts=3,
    base_delay_seconds=1.0,
    max_delay_seconds=15.0,
    backoff_multiplier=2.0,
    jitter=True,
    jitter_seconds=0.5,
    retryable_exceptions=(NetworkError, RateLimitError),
)


class MarketDataTool:
    """Tool for fetching stock market data."""

    @staticmethod
    async def fetch_market_data(ticker: str) -> dict[str, Any]:
        """
        Fetch market data for a single ticker symbol.

        Args:
            ticker: Stock ticker symbol (e.g., "RELIANCE.NS", "TCS.NS", "INFY.NS")

        Returns:
            Dictionary with market data or error message

        Example:
            >>> result = await MarketDataTool.fetch_market_data("RELIANCE.NS")
            >>> print(result["company_name"])
        """
        logger.info("Fetching market data", ticker=ticker)

        async def _fetch() -> dict[str, Any]:
            result = await market_data_service.get_stock_info(ticker)
            return result.model_dump()

        try:
            retry_result = await bounded_retry(
                _fetch,
                policy=_market_data_retry_policy,
            )
        except CircuitBreakerOpenError as exc:
            logger.warning("Circuit breaker open for market data", ticker=ticker, error=str(exc))
            return {
                "error": str(exc),
                "ticker": ticker,
                "error_type": "circuit_breaker_open",
            }

        if not retry_result.succeeded:
            exc = retry_result.exception
            if isinstance(exc, InvalidTickerError):
                logger.warning("Invalid ticker provided", ticker=ticker, error=str(exc))
                return {"error": str(exc), "ticker": ticker, "error_type": "invalid_ticker"}
            if isinstance(exc, DataUnavailableError):
                logger.warning("Market data unavailable", ticker=ticker, error=str(exc))
                return {"error": str(exc), "ticker": ticker, "error_type": "data_unavailable"}
            if isinstance(exc, RateLimitError):
                logger.warning(
                    "Rate limit exceeded fetching market data",
                    ticker=ticker,
                    error=str(exc),
                )
                return {
                    "error": str(exc),
                    "ticker": ticker,
                    "error_type": "rate_limit",
                    "retry_after_seconds": retry_result.total_delay_seconds,
                }
            if isinstance(exc, NetworkError):
                logger.error(
                    "Network error fetching market data",
                    ticker=ticker,
                    error=str(exc),
                )
                return {
                    "error": str(exc),
                    "ticker": ticker,
                    "error_type": "network_error",
                    "retry_after_seconds": retry_result.total_delay_seconds,
                }
            if isinstance(exc, MarketDataServiceError):
                logger.error("Market data service error", ticker=ticker, error=str(exc))
                return {"error": str(exc), "ticker": ticker, "error_type": "service_error"}
            logger.error("Unexpected market data fetch error", ticker=ticker, error=str(exc))
            return {
                "error": f"Unexpected error: {exc!s}",
                "ticker": ticker,
                "error_type": "unexpected_error",
                "retry_after_seconds": retry_result.total_delay_seconds,
            }

        logger.info("Market data fetched", ticker=ticker, attempts=retry_result.attempts)
        return retry_result.value


# Convenience function for direct import
async def fetch_market_data(ticker: str) -> dict[str, Any]:
    """Fetch market data for a ticker symbol."""
    return await MarketDataTool.fetch_market_data(ticker)
