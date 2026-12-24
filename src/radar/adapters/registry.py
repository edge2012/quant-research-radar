"""以模型名称注册和查找 adapter。"""

from collections.abc import Callable

from .base import BaseAdapter

_adapters: dict[str, type[BaseAdapter]] = {}


def register(name: str) -> Callable[[type[BaseAdapter]], type[BaseAdapter]]:
    """注册 adapter 类并拒绝名称冲突。"""
    def decorator(adapter: type[BaseAdapter]) -> type[BaseAdapter]:
        if name in _adapters:
            raise ValueError(f"adapter 已注册：{name}")
        _adapters[name] = adapter
        return adapter

    return decorator


def get(name: str) -> type[BaseAdapter]:
    """返回指定模型名的 adapter 类。"""
    return _adapters[name]
