from datetime import datetime

from fastapi import APIRouter, HTTPException

from models.job import JobStatus
from services.job_service import get_job

router = APIRouter(prefix="/api", tags=["status"])


@router.get("/status/{job_id}", response_model=JobStatus)
async def get_job_status(job_id: str) -> JobStatus:
    data = await get_job(job_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"ジョブが見つかりません: {job_id}")

    freee_expense_id = data.get("freee_expense_id")
    if freee_expense_id is not None and not isinstance(freee_expense_id, str):
        freee_expense_id = str(freee_expense_id)

    return JobStatus(
        job_id=data["job_id"],
        status=data["status"],
        created_at=datetime.fromisoformat(data["created_at"]),
        updated_at=datetime.fromisoformat(data["updated_at"]),
        result=data.get("result"),
        missing_fields=data.get("missing_fields", []),
        warnings=data.get("warnings", []),
        error_message=data.get("error_message"),
        freee_expense_id=freee_expense_id,
        freee_url=data.get("freee_url"),
        freee_details=data.get("freee_details"),
    )
