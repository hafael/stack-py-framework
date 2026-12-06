"""Autum Framework — Reusable core for Autum Stack Py applications."""

from .app import create_app
from .config import AutumSettings, configure_settings, get_settings
from .database import (
    Base,
    TimestampMixin,
    create_db_engine,
    get_db,
    get_engine,
    get_session_local,
    init_db,
    normalize_database_url,
    reset_db,
)
from .repositories import BaseRepository

__version__ = "1.0.0"

__all__ = [
    "AutumSettings",
    "Base",
    "BaseRepository",
    "TimestampMixin",
    "__version__",
    "configure_settings",
    "create_app",
    "create_db_engine",
    "get_db",
    "get_engine",
    "get_session_local",
    "get_settings",
    "init_db",
    "normalize_database_url",
    "reset_db",
]
