from datetime import UTC, datetime
from typing import Any

from google.cloud import firestore

from config import settings

_db: firestore.AsyncClient | None = None


def _get_db() -> firestore.AsyncClient:
    global _db
    if _db is None:
        _db = firestore.AsyncClient(project=settings.google_cloud_project)
    return _db


async def save_job(job_id: str, data: dict[str, Any]) -> None:
    try:
        db = _get_db()
        await db.collection("jobs").document(job_id).set(data)
    except Exception as e:
        raise RuntimeError(f"ジョブ保存に失敗しました: {job_id}") from e


async def get_job(job_id: str) -> dict[str, Any] | None:
    try:
        db = _get_db()
        doc = await db.collection("jobs").document(job_id).get()
        return doc.to_dict() if doc.exists else None
    except Exception as e:
        raise RuntimeError(f"ジョブ取得に失敗しました: {job_id}") from e


async def update_job(job_id: str, updates: dict[str, Any]) -> None:
    try:
        db = _get_db()
        updates["updated_at"] = datetime.now(UTC).isoformat()
        await db.collection("jobs").document(job_id).update(updates)
    except Exception as e:
        raise RuntimeError(f"ジョブ更新に失敗しました: {job_id}") from e


def new_job(job_id: str) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    return {
        "job_id": job_id,
        "status": "processing",
        "created_at": now,
        "updated_at": now,
        "result": None,
        "missing_fields": [],
        "warnings": [],
        "error_message": None,
    }
