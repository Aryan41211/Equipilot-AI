# EquiPilot AI - Backend Schemas Package
# Pydantic models for request/response validation

from backend.schemas.market_data import (
    FundamentalsData,
    MarketData,
    MarketDataToolResponse,
    PriceData,
)
from backend.schemas.news import NewsArticle, NewsResponse
from backend.schemas.report import Citation, ReportSection, ResearchReport, SynthesizedReport
from backend.schemas.research import (
    ResearchRequest,
    ResearchResponse,
    ResearchStatus,
)
from backend.schemas.sentiment import SentimentAnalysis, SentimentScore

__all__ = [
    # Research
    "ResearchRequest",
    "ResearchResponse",
    "ResearchStatus",
    # Market Data
    "MarketData",
    "PriceData",
    "FundamentalsData",
    "MarketDataToolResponse",
    # News
    "NewsArticle",
    "NewsResponse",
    # Sentiment
    "SentimentAnalysis",
    "SentimentScore",
    # Report
    "ResearchReport",
    "ReportSection",
    "Citation",
    # Synthesis
    "SynthesizedReport",
]
