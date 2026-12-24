"""Register the model implementations bundled with the project."""

from . import kronos, mock
from .registry import get, register

__all__ = ["get", "register"]
