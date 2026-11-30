import asyncio
import os
import sys
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.tasks.model import Task, TaskList
from app.tasks.schema import TaskCreate, TaskUpdate
from app.tasks.service import TaskService
from app.users.model import User


DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not configured")


def test_crud_persists_and_enforces_ownership():
    async def run():
        schema = "test_crud_" + uuid4().hex
        admin = create_async_engine(DATABASE_URL)
        engine = None
        created = False
        try:
            async with admin.begin() as conn:
                await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            created = True
            engine = create_async_engine(DATABASE_URL, connect_args={"options": f"-csearch_path={schema}"})
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            async with sessions() as db:
                user = User(id=uuid4(), display_name="Owner")
                other = User(id=uuid4(), display_name="Other")
                db.add_all([user, other])
                await db.commit()
                service = TaskService(db)
                task = await service.create_task(TaskCreate(title="  Example  "), user)
                task_id = task.id
                assert task.title == "Example" and task.status == "pending"
                assert len(await service.list_tasks(user)) == 1
                assert await service.list_tasks(other) == []
                updated = await service.update_task(user, task_id, TaskUpdate(status="completed"))
                assert updated.completed_at is not None
                reopened = await service.update_task(user, task_id, TaskUpdate(status="pending"))
                assert reopened.completed_at is None
                await service.delete_task(user, task_id)
                assert await service.list_tasks(user) == []
                persisted = await db.get(Task, task_id)
                assert persisted.deleted_at is not None
        finally:
            if engine is not None:
                await engine.dispose()
            if created:
                async with admin.begin() as conn:
                    await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()
    if sys.platform == "win32":
        asyncio.run(run(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(run())
