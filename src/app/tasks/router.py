from uuid import UUID

from fastapi import APIRouter, Depends, Response

from ..users.auth import get_current_user
from ..users.model import User
from .schema import TaskCreate, TaskRead, TaskStatus, TaskUpdate
from .service import TaskService

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskRead])
async def list_tasks(
    list_id: UUID | None = None,
    status: TaskStatus | None = None,
    current_user: User = Depends(get_current_user),
    service: TaskService = Depends(),
):
    return await service.list_tasks(current_user, list_id, status)


@router.get("/{task_id}", response_model=TaskRead)
async def get_task(
    task_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TaskService = Depends(),
):
    return await service.get_task(current_user, task_id)


@router.post("", response_model=TaskRead, status_code=201)
async def create_task(
    task: TaskCreate,
    current_user: User = Depends(get_current_user),
    service: TaskService = Depends(),
):
    return await service.create_task(task, current_user)


@router.patch("/{task_id}", response_model=TaskRead)
async def update_task(
    task_id: UUID,
    task: TaskUpdate,
    current_user: User = Depends(get_current_user),
    service: TaskService = Depends(),
):
    return await service.update_task(current_user, task_id, task)


@router.delete("/{task_id}", status_code=204)
async def delete_task(
    task_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TaskService = Depends(),
):
    await service.delete_task(current_user, task_id)
    return Response(status_code=204)
