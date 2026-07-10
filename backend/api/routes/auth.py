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
                "scope": token_data.get("scope"),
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


@router.post("/freee/revoke")
async def freee_revoke_token() -> dict[str, str]:
    """保存済みトークンを削除し、Freee 側の同意記録も失効させる。
    アプリのスコープを追加した後は、これを呼ばないと Freee がキャッシュ済みの
    古い同意記録を再利用してしまい、新しいスコープが付与されない。
    """
    import httpx

    db = _get_db()
    doc = await db.collection("freee_tokens").document("default").get()

    revoke_status = "no_token"
    if doc.exists:
        data = doc.to_dict() or {}
        access_token = data.get("access_token")
        if access_token:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    r = await client.post(
                        "https://accounts.secure.freee.co.jp/public_api/revoke",
                        data={
                            "client_id": settings.freee_client_id,
                            "client_secret": settings.freee_client_secret,
                            "token": access_token,
                        },
                    )
                revoke_status = f"freee_revoke_{r.status_code}"
            except Exception as e:
                revoke_status = f"freee_revoke_error: {e}"

    await db.collection("freee_tokens").document("default").delete()
    return {"status": "revoked", "freee_revoke": revoke_status}


@router.get("/freee/status")
async def freee_auth_status() -> dict[str, bool]:
    if settings.demo_mode:
        return {"connected": True, "demo": True}
    db = _get_db()
    doc = await db.collection("freee_tokens").document("default").get()
    return {"connected": doc.exists, "demo": False}


@router.get("/freee/debug")
async def freee_debug() -> dict:
    """Freee API の呼び出しを直接試して、生の応答を返す (デバッグ用)。
    トークン本体は返さない。
    """
    import httpx

    from agents.tools.call_freee_api import _get_access_token

    db = _get_db()
    doc = await db.collection("freee_tokens").document("default").get()
    if not doc.exists:
        return {"error": "no_token"}

    data = doc.to_dict() or {}
    saved_at = data.get("saved_at")
    expires_in = data.get("expires_in")
    scope = data.get("scope")

    try:
        token = await _get_access_token("default")
    except Exception as e:
        return {"error": f"token_load_failed: {e}"}

    results = {}
    company_id: int | None = None
    async with httpx.AsyncClient(timeout=30.0) as http:
        headers = {"Authorization": f"Bearer {token}"}
        # /api/1/companies
        r1 = await http.get("https://api.freee.co.jp/api/1/companies", headers=headers)
        results["companies"] = {
            "status": r1.status_code,
            "body": r1.text[:400],
        }
        companies = r1.json().get("companies", []) if r1.status_code == 200 else []
        if companies:
            # call_freee_api._get_company_id と同じロジック (admin優先)
            def _prio(c: dict) -> int:
                r = c.get("role", "")
                return 0 if r == "admin" else (2 if r == "product_linkage" else 1)

            company_id = sorted(companies, key=_prio)[0]["id"]
            # /api/1/account_items
            r2 = await http.get(
                "https://api.freee.co.jp/api/1/account_items",
                headers=headers,
                params={"company_id": company_id},
            )
            results["account_items"] = {
                "status": r2.status_code,
                "body": r2.text[:600],
            }
            # /api/1/sections
            r3 = await http.get(
                "https://api.freee.co.jp/api/1/sections",
                headers=headers,
                params={"company_id": company_id},
            )
            results["sections"] = {
                "status": r3.status_code,
                "body": r3.text[:600],
            }
            # /api/1/expense_application_line_templates
            r4 = await http.get(
                "https://api.freee.co.jp/api/1/expense_application_line_templates",
                headers=headers,
                params={"company_id": company_id},
            )
            results["expense_application_line_templates"] = {
                "status": r4.status_code,
                "body": r4.text[:1000],
            }
            # /api/1/approval_flow_routes (全経路)
            r5 = await http.get(
                "https://api.freee.co.jp/api/1/approval_flow_routes",
                headers=headers,
                params={"company_id": company_id},
            )
            results["approval_flow_routes_all"] = {
                "status": r5.status_code,
                "body": r5.text[:1500],
            }
            # /api/1/approval_flow_routes?usage=ExpenseApplication
            r5b = await http.get(
                "https://api.freee.co.jp/api/1/approval_flow_routes",
                headers=headers,
                params={"company_id": company_id, "usage": "ExpenseApplication"},
            )
            results["approval_flow_routes_expense"] = {
                "status": r5b.status_code,
                "body": r5b.text[:1500],
            }
            # /api/1/approval_requests/forms
            r6 = await http.get(
                "https://api.freee.co.jp/api/1/approval_requests/forms",
                headers=headers,
                params={"company_id": company_id},
            )
            results["approval_requests_forms"] = {
                "status": r6.status_code,
                "body": r6.text[:1500],
            }

    return {
        "token_saved_at": saved_at,
        "token_expires_in": expires_in,
        "token_scope": scope,
        "selected_company_id": company_id,
        "companies_count": len(companies),
        "results": results,
    }
