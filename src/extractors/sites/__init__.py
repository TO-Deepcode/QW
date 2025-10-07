"""Site-specific extractors override generic HTML parsing when needed."""

from .coindesk import CoinDeskExtractor
from .cointelegraph import CoinTelegraphExtractor

__all__ = [
    "CoinDeskExtractor",
    "CoinTelegraphExtractor",
]

