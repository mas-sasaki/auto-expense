from io import BytesIO
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient

from main import app

_MOCK_EXTRACTED = {"amount": 1000, "vendor": "テスト商店", "date": "2026-07-10"}
_MOCK_AGENT_RESULT = {
    "status": "incomplete",
    "freee_id": None,
    "extracted_data": _MOCK_EXTRACTED,
    "missing_fields": [
        {
            "field_key": "account_item_id",
            "label": "勘定科目",
            "type": "select",
            "options": [{"value": "1", "label": "旅費交通費"}],
            "reason": "勘定科目の指定が必要です",
        }
    ],
    "message": "勘定科目が必要です",
}


async def test_analyze_receipt_invalid_mime_type() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/api/analyze-receipt",
            files={"file": ("doc.txt", BytesIO(b"text content"), "text/plain")},
        )

    assert res.status_code == 400
    assert "サポートされていないファイル形式" in res.json()["detail"]


async def test_analyze_receipt_success_returns_job_id() -> None:
    fake_image = BytesIO(b"\xff\xd8\xff" + b"\x00" * 100)

    with (
        patch("api.routes.receipt.save_job", new_callable=AsyncMock),
        patch("api.routes.receipt.update_job", new_callable=AsyncMock),
        patch(
            "api.routes.receipt.analyze_receipt_with_gemini",
            new_callable=AsyncMock,
            return_value=_MOCK_EXTRACTED,
        ),
        patch(
            "api.routes.receipt.run_expense_agent",
            new_callable=AsyncMock,
            return_value=_MOCK_AGENT_RESULT,
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.post(
                "/api/analyze-receipt",
                files={"file": ("receipt.jpg", fake_image, "image/jpeg")},
            )

    assert res.status_code == 200
    data = res.json()
    assert "job_id" in data
    assert data["status"] == "processing"


async def test_submit_expense_calls_agent() -> None:
    mock_result = {
        "status": "ready",
        "freee_id": "12345",
        "message": "登録完了",
    }

    with patch(
        "api.routes.receipt.run_expense_agent",
        new_callable=AsyncMock,
        return_value=mock_result,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.post(
                "/api/submit-expense",
                json={"job_id": "test-job", "user_data": {"account_item_id": 1}},
            )

    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["freee_expense_id"] == "12345"
