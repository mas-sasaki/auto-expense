from datetime import UTC, datetime
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient

from main import app


async def test_get_status_returns_404_for_unknown_job() -> None:
    with patch("api.routes.status.get_job", return_value=None):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get("/api/status/unknown-job-id")

    assert res.status_code == 404


async def test_get_status_returns_job_data() -> None:
    now = datetime.now(UTC).isoformat()
    mock_job = {
        "job_id": "test-job",
        "status": "ready",
        "created_at": now,
        "updated_at": now,
        "result": {"amount": 1000},
        "missing_fields": [],
        "error_message": None,
    }

    with patch("api.routes.status.get_job", return_value=mock_job):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get("/api/status/test-job")

    assert res.status_code == 200
    data = res.json()
    assert data["job_id"] == "test-job"
    assert data["status"] == "ready"
