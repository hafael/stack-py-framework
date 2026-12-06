from typing import Any, Generator, Optional

from sqlalchemy import Column, DateTime, Engine, create_engine, func
from sqlalchemy.orm import Session, declarative_base, sessionmaker

Base = declarative_base()


class TimestampMixin:
    """Reusable SQLAlchemy mixin adding UTC ``created_at`` and ``updated_at`` columns."""

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


def normalize_database_url(url: str) -> str:
    """Normalize mysql:// and mariadb:// URLs to use the PyMySQL driver."""
    if url.startswith("mysql://"):
        return "mysql+pymysql://" + url[len("mysql://") :]
    if url.startswith("mariadb://"):
        return "mysql+pymysql://" + url[len("mariadb://") :]
    if url.startswith("mariadb+pymysql://"):
        return "mysql+pymysql://" + url[len("mariadb+pymysql://") :]
    return url


def create_db_engine(database_url: str, **engine_kwargs: Any) -> Engine:
    """Create a SQLAlchemy Engine with sensible defaults for SQLite vs. server DBs."""
    normalized_url = normalize_database_url(database_url)
    kwargs: dict[str, Any] = {}
    if normalized_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_pre_ping"] = True
        kwargs["pool_recycle"] = 3600
    kwargs.update(engine_kwargs)
    return create_engine(normalized_url, **kwargs)


_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker[Session]] = None


def init_db(
    database_url: str, **engine_kwargs: Any
) -> tuple[Engine, sessionmaker[Session]]:
    """Initialize the module-level SQLAlchemy Engine and SessionLocal factory."""
    global _engine, _SessionLocal
    _engine = create_db_engine(database_url, **engine_kwargs)
    _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
    return _engine, _SessionLocal


def reset_db() -> None:
    """Dispose the active engine (if any) and reset module-level DB state."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def get_engine() -> Engine:
    """Return the active SQLAlchemy Engine or raise if ``init_db`` has not been called."""
    if _engine is None:
        raise RuntimeError("Database is not initialized. Call init_db(database_url) first.")
    return _engine


def get_session_local() -> sessionmaker[Session]:
    """Return the active sessionmaker or raise if ``init_db`` has not been called."""
    if _SessionLocal is None:
        raise RuntimeError("Database is not initialized. Call init_db(database_url) first.")
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    session_factory = get_session_local()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
