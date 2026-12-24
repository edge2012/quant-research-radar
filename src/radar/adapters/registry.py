"""Register and look up adapters by model name."""

from collections.abc import Callable

from .base import BaseAdapter

_adapters: dict[str, type[BaseAdapter]] = {}


def register(name: str) -> Callable[[type[BaseAdapter]], type[BaseAdapter]]:
    """Register an adapter class and reject duplicate names."""
    def decorator(adapter: type[BaseAdapter]) -> type[BaseAdapter]:
        if name in _adapters:
            raise ValueError(f"Adapter already registered: {name}")
        _adapters[name] = adapter
        return adapter

    return decorator


def get(name: str) -> type[BaseAdapter]:
    """Return the adapter class for the requested model name."""
    return _adapters[name]
