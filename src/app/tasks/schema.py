from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class TaskStatus(StrEnum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"


class TaskFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str | None = Field(default=None, max_length=1000)
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    due_date: date | None = None
    parent_task_id: UUID | None = None


class TaskCreate(TaskFields):
    title: str = Field(min_length=1, max_length=200)
    list_id: UUID | None = None

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value):
        return value.strip() if isinstance(value, str) else value


class TaskUpdate(TaskFields):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: TaskStatus | None = None
    list_id: UUID | None = None

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        for field in ("title", "status", "list_id"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    list_id: UUID
    parent_task_id: UUID | None
    title: str
    description: str | None
    status: TaskStatus
    planned_start_date: date | None
    planned_end_date: date | None
    due_date: date | None
    created_at: datetime
    last_edited_at: datetime | None
    completed_at: datetime | None
    created_by: str
