from unittest.mock import AsyncMock, MagicMock, patch

from httpx import ASGITransport, AsyncClient

import api.routes.auth as auth_module
from main import app


async def test_freee_auth_start_redirects() -> None:
    with patch(
        "api.routes.auth.get_oauth_authorization_url",
        return_value="https://accounts.secure.freee.co.jp/public_api/authorize?dummy",
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get("/api/auth/freee", follow_redirects=False)

    assert res.status_code == 307
    assert res.headers["location"].startswith("https://accounts.secure.freee.co.jp")


async def test_freee_auth_callback_invalid_state() -> None:
    auth_module._state_store.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get(
            "/api/auth/freee/callback", params={"code": "abc", "state": "invalid"}
        )

    assert res.status_code == 400


async def test_freee_auth_callback_success() -> None:
    state = "test-state-xyz"
    auth_module._state_store[state] = "pending"

    mock_token = {
        "access_token": "test-access-token",
        "refresh_token": "test-refresh-token",
        "expires_in": 3600,
        "token_type": "Bearer",
    }

    mock_doc_ref = AsyncMock()
    mock_collection = MagicMock()
    mock_collection.document.return_value.set = mock_doc_ref
    mock_db = MagicMock()
    mock_db.collection.return_value = mock_collection

    with (
        patch(
            "api.routes.auth.exchange_code_for_token",
            new_callable=AsyncMock,
            return_value=mock_token,
        ),
        patch("api.routes.auth._get_db", return_value=mock_db),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get(
                "/api/auth/freee/callback",
                params={"code": "auth-code", "state": state},
                follow_redirects=False,
            )

    assert res.status_code in (302, 307)
    assert "freee=connected" in res.headers["location"]
    assert state not in auth_module._state_store


async def test_freee_auth_status_connected() -> None:
    mock_doc = MagicMock()
    mock_doc.exists = True
    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value.get = AsyncMock(return_value=mock_doc)

    with patch("api.routes.auth._get_db", return_value=mock_db):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get("/api/auth/freee/status")

    assert res.status_code == 200
    assert res.json() == {"connected": True}


async def test_freee_auth_status_not_connected() -> None:
    mock_doc = MagicMock()
    mock_doc.exists = False
    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value.get = AsyncMock(return_value=mock_doc)

    with patch("api.routes.auth._get_db", return_value=mock_db):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get("/api/auth/freee/status")

    assert res.status_code == 200
    assert res.json() == {"connected": False}
