from pydantic import BaseModel
import pytest
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import declarative_base

from autum.database import (
    TimestampMixin,
    get_db,
    get_engine,
    get_session_local,
    init_db,
    normalize_database_url,
    reset_db,
)
from autum.repositories import BaseRepository


def test_normalize_database_url():
    assert normalize_database_url("mysql://u:p@h/db") == "mysql+pymysql://u:p@h/db"
    assert normalize_database_url("mariadb://u:p@h/db") == "mysql+pymysql://u:p@h/db"
    assert (
        normalize_database_url("mariadb+pymysql://u:p@h/db")
        == "mysql+pymysql://u:p@h/db"
    )
    assert normalize_database_url("sqlite:///./test.db") == "sqlite:///./test.db"


def test_db_requires_init_db():
    reset_db()
    with pytest.raises(RuntimeError, match="init_db"):
        get_engine()
    with pytest.raises(RuntimeError, match="init_db"):
        get_session_local()
    with pytest.raises(RuntimeError, match="init_db"):
        next(get_db())


def test_init_db_and_base_repository_crud():
    LocalBase = declarative_base()

    class Item(LocalBase, TimestampMixin):
        __tablename__ = "items"
        id = Column(Integer, primary_key=True, index=True)
        name = Column(String, nullable=False)

    class ItemCreate(BaseModel):
        name: str

    class ItemUpdate(BaseModel):
        name: str | None = None

    engine, _ = init_db("sqlite:///:memory:")
    try:
        LocalBase.metadata.create_all(bind=engine)
        repo = BaseRepository[Item, ItemCreate, ItemUpdate](Item)

        db_gen = get_db()
        db = next(db_gen)
        try:
            created = repo.create(db, obj_in=ItemCreate(name="Alpha"))
            assert created.id is not None
            assert created.name == "Alpha"
            assert created.created_at is not None

            fetched = repo.get(db, created.id)
            assert fetched is not None
            assert fetched.name == "Alpha"

            all_items = repo.get_multi(db)
            assert len(all_items) == 1

            updated = repo.update(db, db_obj=created, obj_in=ItemUpdate(name="Beta"))
            assert updated.name == "Beta"

            updated_dict = repo.update(db, db_obj=updated, obj_in={"name": "Gamma"})
            assert updated_dict.name == "Gamma"

            removed = repo.remove(db, id=created.id)
            assert removed is not None
            assert repo.get(db, created.id) is None
        finally:
            try:
                next(db_gen)
            except StopIteration:
                pass
    finally:
        reset_db()
