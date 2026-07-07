from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel


class JobStatus(BaseModel):
    job_id: str
    status: Literal["processing", "incomplete", "ready", "failed"]
    created_at: datetime
    updated_at: datetime
    result: dict[str, Any] | None = None
    missing_fields: list[dict[str, Any]] = []
    error_message: str | None = None
