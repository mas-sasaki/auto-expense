from datetime import UTC, datetime
import os
import secrets

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from config import settings
from services.freee_client import exchange_code_for_token, get_oauth_authorization_url
from services.job_service import _get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])

_REDIRECT_URI = os.environ.get(
    "FREEE_REDIRECT_URI", "http://localhost:8000/api/auth/freee/callback"
)
_FRONTEND_BASE_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
_FRONTEND_SUCCESS_URL = f"{_FRONTEND_BASE_URL}/?freee=connected"
_FRONTEND_ERROR_URL = f"{_FRONTEND_BASE_URL}/?freee=error"

_state_store: dict[str, str] = {}


@router.get("/freee")
async def freee_auth_start(force: bool = False) -> RedirectResponse:
    if settings.demo_mode and not force:
        return RedirectResponse(url=f"{_FRONTEND_BASE_URL}/?freee=demo")
    state = secrets.token_urlsafe(16)
    _state_store[state] = "pending"
    url = get_oauth_authorization_url(redirect_uri=_REDIRECT_URI, state=state)
    return RedirectResponse(url=url)


@router.get("/freee/callback")
async def freee_auth_callback(code: str, state: str) -> RedirectResponse:
    if state not in _state_store:
        raise HTTPException(status_code=400, detail="不正なstateパラメータです")
    del _state_store[state]

    try:
        token_data = await exchange_code_for_token(
            code=code,
            redirect_uri=_REDIRECT_URI,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"トークン取得に失敗しました: {e}") from e

    # テスト用: "default" ユーザーとして保存
    # 本番では Firebase Auth のユーザーIDを使う
    user_id = "default"
    db = _get_db()
    await (
        db.collection("freee_tokens")
        .document(user_id)
        .set(
            {
                "access_token": token_data["access_token"],
                "refresh_token": token_data.get("refresh_token"),
                "expires_in": token_data.get("expires_in"),
                "token_type": token_data.get("token_type"),
                "saved_at": datetime.now(UTC).isoformat(),
            }
        )
    )

    return RedirectResponse(url=_FRONTEND_SUCCESS_URL)


class TokenRequest(BaseModel):
    access_token: str
    refresh_token: str | None = None


@router.post("/freee/token")
async def freee_set_token(req: TokenRequest) -> dict[str, str]:
    """Freeeデベロッパーコンソールから取得したトークンを直接設定する（テスト用）。"""
    db = _get_db()
    await (
        db.collection("freee_tokens")
        .document("default")
        .set(
            {
                "access_token": req.access_token,
                "refresh_token": req.refresh_token,
                "saved_at": datetime.now(UTC).isoformat(),
                "expires_in": 86400,
            }
        )
    )
    return {"status": "ok"}


@router.get("/freee/status")
async def freee_auth_status() -> dict[str, bool]:
    if settings.demo_mode:
        return {"connected": True, "demo": True}
    db = _get_db()
    doc = await db.collection("freee_tokens").document("default").get()
    return {"connected": doc.exists, "demo": False}
