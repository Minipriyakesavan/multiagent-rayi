"""
providers/ — AI backend adapters.

Public exports used by the rest of the system:

    from multiagent.providers import ProviderRegistry
    from multiagent.providers import (
        ProviderError, ProviderAuthError,
        ProviderRateLimitError, ProviderServerError, ProviderTimeoutError,
    )

The IProvider Protocol lives in multiagent.types — import it from there.
"""

from .base import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderServerError,
    ProviderTimeoutError,
)
from .registry import ProviderRegistry

__all__ = [
    "ProviderRegistry",
    "ProviderError",
    "ProviderAuthError",
    "ProviderRateLimitError",
    "ProviderServerError",
    "ProviderTimeoutError",
]
