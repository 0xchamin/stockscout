"""Financial Modeling Prep fetcher — stubbed until API key is configured.

FMP free tier (250 req/day) provides:
- Detailed financial statements
- Earnings calendar endpoint
- Batch screening endpoints

Sign up at https://financialmodelingprep.com for a free API key.
"""

from __future__ import annotations


class FMPNotConfiguredError(Exception):
    """Raised when FMP is called without an API key."""


class FMPFetcher:
    """FMP API client — activate by setting api_key."""

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key
        self.base_url = "https://financialmodelingprep.com/api/v3"

    @property
    def is_configured(self) -> bool:
        return self.api_key is not None

    async def get_earnings_calendar(self, *args, **kwargs):
        raise FMPNotConfiguredError(
            "FMP API key not set. Sign up at financialmodelingprep.com "
            "and configure in ~/.stockscout/config.toml"
        )

    async def get_financial_statements(self, *args, **kwargs):
        raise FMPNotConfiguredError(
            "FMP API key not set. Sign up at financialmodelingprep.com "
            "and configure in ~/.stockscout/config.toml"
        )
