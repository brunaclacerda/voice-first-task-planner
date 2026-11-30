from fastapi import Depends, HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import get_settings
from ..core.database import AsyncSessionLocal, get_async_db
from .model import User


def validate_mock_auth_environment() -> None:
    if get_settings().environment not in {"development", "test"}:
        raise RuntimeError("Mock authentication is only allowed in development or test")


async def ensure_mock_user() -> None:
    settings = get_settings()
    statement = (
        insert(User)
        .values(id=settings.mock_user_id, display_name=settings.mock_user_name)
        .on_conflict_do_nothing(index_elements=[User.id])
    )
    async with AsyncSessionLocal() as session:
        await session.execute(statement)
        await session.commit()


async def get_current_user(db: AsyncSession = Depends(get_async_db)) -> User:
    user = await db.get(User, get_settings().mock_user_id)
    if user is None:
        raise HTTPException(status_code=500, detail="Mock user is missing")
    return user
