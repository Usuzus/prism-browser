"""Core shared modules for Prizm Browser."""

from .storage import ProfileStore, DEFAULT_SETTINGS, DEFAULT_SHORTCUTS
from .blocker import AdBlocker, DEFAULT_RULES
from .fetcher import Fetcher, FetchResult, resolve_input, is_safe_url

__all__ = [
    "ProfileStore",
    "DEFAULT_SETTINGS",
    "DEFAULT_SHORTCUTS",
    "AdBlocker",
    "DEFAULT_RULES",
    "Fetcher",
    "FetchResult",
    "resolve_input",
    "is_safe_url",
]
