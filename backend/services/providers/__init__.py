import os

from services.providers.base import DataProvider
from services.providers.openaq import OpenAQProvider

_PROVIDERS = {"openaq": OpenAQProvider}
_instances = {}


def get_provider(name=None):
    name = (name or os.getenv("DATA_PROVIDER", "openaq")).lower()

    if name not in _PROVIDERS:
        raise ValueError(f"unknown data provider: {name!r}")

    if name not in _instances:
        _instances[name] = _PROVIDERS[name]()

    return _instances[name]


__all__ = ["DataProvider", "OpenAQProvider", "get_provider"]
