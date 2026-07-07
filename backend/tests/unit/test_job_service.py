from unittest.mock import AsyncMock, MagicMock, patch

from services.job_service import get_job, new_job, save_job


def test_new_job_has_expected_fields() -> None:
    job = new_job("test-job-id")
    assert job["job_id"] == "test-job-id"
    assert job["status"] == "processing"
    assert job["result"] is None
    assert job["missing_fields"] == []
    assert job["error_message"] is None


async def test_save_job_calls_firestore() -> None:
    mock_collection = AsyncMock()
    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value.set = mock_collection

    with patch("services.job_service._db", mock_db):
        await save_job("job-1", {"status": "processing"})

    mock_db.collection.assert_called_once_with("jobs")
    mock_collection.assert_awaited_once()


async def test_get_job_returns_none_when_not_found() -> None:
    mock_doc = MagicMock()
    mock_doc.exists = False
    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value.get = AsyncMock(return_value=mock_doc)

    with patch("services.job_service._db", mock_db):
        result = await get_job("nonexistent")

    assert result is None
