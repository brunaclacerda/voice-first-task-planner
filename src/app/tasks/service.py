from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_async_db
from .model import Task, TaskList


def invalid(field, message):
    raise HTTPException(
        status_code=422,
        detail={
            "status": 422,
            "message": "Request validation failed.",
            "errors": [{"field": field, "message": message}],
        },
    )


class TaskService:
    def __init__(self, db: AsyncSession = Depends(get_async_db)):
        self.db = db

    async def list_tasks(self, user, list_id=None, status=None):
        query = (
            select(Task)
            .join(TaskList, Task.list_id == TaskList.id)
            .where(
                TaskList.user_id == user.id,
                Task.user_id == user.id,
                Task.deleted_at.is_(None),
            )
        )
        if list_id is not None:
            query = query.where(Task.list_id == list_id)
        if status is not None:
            query = query.where(Task.status == status)
        return (
            await self.db.scalars(
                query.order_by(Task.created_at.desc(), Task.id.desc())
            )
        ).all()

    async def get_task(self, user, task_id):
        query = (
            select(Task)
            .join(TaskList, Task.list_id == TaskList.id)
            .where(
                Task.id == task_id,
                Task.user_id == user.id,
                TaskList.user_id == user.id,
                Task.deleted_at.is_(None),
            )
        )
        task = await self.db.scalar(query)
        if task is None:
            raise HTTPException(404, detail="Task not found.")
        return task

    async def get_list(self, user, list_id):
        task_list = await self.db.scalar(
            select(TaskList).where(TaskList.id == list_id, TaskList.user_id == user.id)
        )
        if task_list is None:
            raise HTTPException(404, detail="List not found.")
        return task_list

    async def inbox(self, user):
        await self.db.execute(
            insert(TaskList)
            .values(user_id=user.id, name="Inbox")
            .on_conflict_do_nothing(index_elements=[TaskList.user_id, TaskList.name])
        )
        return await self.db.scalar(
            select(TaskList).where(
                TaskList.user_id == user.id, TaskList.name == "Inbox"
            )
        )

    def validate_dates(self, user, values, changed):
        today = datetime.now(ZoneInfo(user.timezone or "UTC")).date()
        for field in ("planned_start_date", "planned_end_date"):
            if (
                field in changed
                and values.get(field) is not None
                and values[field] < today - timedelta(days=30)
            ):
                invalid(field, "Date cannot be more than 30 days in the past.")
        start, end = values.get("planned_start_date"), values.get("planned_end_date")
        if start and end and end < start:
            invalid(
                "planned_end_date",
                "Planned end date must be on or after the start date.",
            )

    async def descendants(self, task):
        tree = select(Task.id).where(Task.id == task.id).cte(recursive=True)
        tree = tree.union_all(select(Task.id).where(Task.parent_task_id == tree.c.id))
        return (
            await self.db.scalars(select(Task).where(Task.id.in_(select(tree.c.id))))
        ).all()

    async def create_task(self, payload, user):
        values = payload.model_dump()
        self.validate_dates(user, values, values.keys())
        task_list = (
            await self.get_list(user, values["list_id"])
            if values["list_id"]
            else await self.inbox(user)
        )
        values["list_id"] = task_list.id
        if values["parent_task_id"]:
            parent = await self.get_task(user, values["parent_task_id"])
            if parent.list_id != task_list.id:
                invalid("parent_task_id", "Parent and task must share a list.")
        task = Task(**values, user_id=user.id, status="pending", created_by="user")
        self.db.add(task)
        await self.db.commit()
        return task

    async def update_task(self, user, task_id, payload):
        task = await self.get_task(user, task_id)
        changes = payload.model_dump(exclude_unset=True)
        values = {
            field: changes.get(field, getattr(task, field))
            for field in ("planned_start_date", "planned_end_date")
        }
        changed_dates = {
            field
            for field in values
            if field in changes and changes[field] != getattr(task, field)
        }
        self.validate_dates(user, values, changed_dates)
        descendants = await self.descendants(task)
        moving = "list_id" in changes and changes["list_id"] != task.list_id
        if moving:
            if task.parent_task_id is not None or "parent_task_id" in changes:
                invalid("list_id", "Only root tasks can move without reparenting.")
            await self.get_list(user, changes["list_id"])
            for child in descendants:
                child.list_id = changes["list_id"]
        if changes.get("parent_task_id"):
            parent = await self.get_task(user, changes["parent_task_id"])
            if (
                parent.id in {child.id for child in descendants}
                or parent.list_id != task.list_id
            ):
                invalid(
                    "parent_task_id",
                    "Parent must be in the same list and outside the task tree.",
                )
        now = datetime.now(timezone.utc)
        if "status" in changes and changes["status"] != task.status:
            task.completed_at = now if changes["status"] == "completed" else None
        for field, value in changes.items():
            setattr(task, field, value)
        task.last_edited_at = now
        await self.db.commit()
        return task

    async def delete_task(self, user, task_id):
        task = await self.get_task(user, task_id)
        now = datetime.now(timezone.utc)
        for child in await self.descendants(task):
            child.status = task.status
            child.deleted_at = now
            child.deleted_by = "user"
        await self.db.commit()
