from typing import Any, Optional, Type

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..repositories.base import BaseRepository
from .schemas import UserCreate, UserUpdate


class UserRepository(BaseRepository[Any, UserCreate, UserUpdate]):
    """Repository for Autum user models."""

    def __init__(self, user_model: Type[Any]) -> None:
        super().__init__(user_model)

    def get_by_email(self, db: Session, email: str) -> Optional[Any]:
        return db.query(self.model).filter(self.model.email == email).first()

    def get_by_username(self, db: Session, username: str) -> Optional[Any]:
        return (
            db.query(self.model)
            .filter(func.lower(self.model.username) == username.lower())
            .first()
        )
