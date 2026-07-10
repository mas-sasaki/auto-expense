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
    warnings: list[str] = []
    error_message: str | None = None
    # analyze-receipt のバックグラウンド処理で Freee 経費申請を作成した場合にセット
    freee_expense_id: str | None = None
    freee_url: str | None = None
    freee_details: dict[str, Any] | None = None
