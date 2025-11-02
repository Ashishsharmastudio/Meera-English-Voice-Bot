"""
English-only Voice Bot — Pipecat + FastAPI.
Exports settings and MeeraBot for easy imports.
"""
from .config import settings
from .pipeline import MeeraBot

__all__ = ["settings", "MeeraBot"]
__version__ = "0.2.0"
