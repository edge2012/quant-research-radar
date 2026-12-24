"""注册随项目提供的模型实现。"""

from . import kronos, mock
from .registry import get, register

__all__ = ["get", "register"]
