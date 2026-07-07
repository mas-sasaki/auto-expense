from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient

from main import app

_VALID_REQUEST = {
    "date": "2026-07-10",
    "from_station": "新宿",
    "to_station": "渋谷",
    "purpose": "顧客訪問",
    "memo_tag": "HS-001",
    "department": "営業部",
}

_MOCK_ROUTES = [{"total_fare": 200, "summary": "JR山手線"}]
_MOCK_AGENT_RESULT = {
    "status": "ready",
    "freee_id": "99",
    "extracted_data": {},
    "missing_fields": [],
    "message": "登録完了",
}


async def test_create_transportation_returns_job_id() -> None:
    with (
        patch("api.routes.transportation.save_job", new_callable=AsyncMock),
        patch("api.routes.transportation.update_job", new_callable=AsyncMock),
        patch(
            "api.routes.transportation.search_route",
            new_callable=AsyncMock,
            return_value=_MOCK_ROUTES,
        ),
        patch(
            "api.routes.transportation.run_expense_agent",
            new_callable=AsyncMock,
            return_value=_MOCK_AGENT_RESULT,
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.post("/api/transportation", json=_VALID_REQUEST)

    assert res.status_code == 200
    data = res.json()
    assert "job_id" in data
    assert data["status"] == "processing"


async def test_create_transportation_missing_required_field() -> None:
    incomplete = {k: v for k, v in _VALID_REQUEST.items() if k != "from_station"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/api/transportation", json=incomplete)

    assert res.status_code == 422
