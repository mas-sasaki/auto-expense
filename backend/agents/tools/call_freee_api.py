from datetime import UTC, datetime
import logging
from typing import Any

from google.cloud import firestore
import httpx

from config import settings

_logger = logging.getLogger(__name__)

_db: firestore.AsyncClient | None = None
_company_id_cache: dict[str, int] = {}

_FREEE_BASE_URL = "https://api.freee.co.jp"
_FREEE_TOKEN_URL = "https://accounts.secure.freee.co.jp/public_api/token"


def _get_db() -> firestore.AsyncClient:
    global _db
    if _db is None:
        _db = firestore.AsyncClient(project=settings.google_cloud_project)
    return _db


async def _refresh_token(user_id: str, data: dict[str, Any]) -> str:
    """リフレッシュトークンを使ってアクセストークンを更新する。"""
    refresh_token = data.get("refresh_token")
    if not refresh_token:
        raise RuntimeError("リフレッシュトークンがありません。再度Freee連携を行ってください。")

    async with httpx.AsyncClient(timeout=30.0) as http:
        res = await http.post(
            _FREEE_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": settings.freee_client_id,
                "client_secret": settings.freee_client_secret,
                "refresh_token": refresh_token,
            },
        )
        res.raise_for_status()
        new_token = res.json()

    db = _get_db()
    await (
        db.collection("freee_tokens")
        .document(user_id)
        .update(
            {
                "access_token": new_token["access_token"],
                "refresh_token": new_token.get("refresh_token", refresh_token),
                "expires_in": new_token.get("expires_in"),
                "saved_at": datetime.now(UTC).isoformat(),
            }
        )
    )
    return new_token["access_token"]


async def _get_access_token(user_id: str) -> str:
    """アクセストークンを取得し、期限切れなら自動リフレッシュする。"""
    db = _get_db()
    doc = await db.collection("freee_tokens").document(user_id).get()
    if not doc.exists:
        raise RuntimeError(f"Freee認証情報が見つかりません: {user_id}")

    data = doc.to_dict() or {}
    saved_at = data.get("saved_at")
    expires_in = data.get("expires_in", 86400)

    if saved_at:
        elapsed = (datetime.now(UTC) - datetime.fromisoformat(saved_at)).total_seconds()
        if elapsed >= expires_in - 300:  # 5分前にリフレッシュ
            return await _refresh_token(user_id, data)

    return data["access_token"]


async def _get_company_id(access_token: str, user_id: str) -> int:
    """ユーザーのデフォルト事業所IDを取得してキャッシュする。

    role が `product_linkage` の事業所はマスタ取得APIに権限がないため、
    admin/full 権限の事業所を優先的に選択する。
    """
    if user_id in _company_id_cache:
        return _company_id_cache[user_id]

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=30.0) as http:
        res = await http.get(f"{_FREEE_BASE_URL}/api/1/companies", headers=headers)
        res.raise_for_status()
        data = res.json()

    companies = data.get("companies", [])
    if not companies:
        detail = f"keys: {list(data.keys())}, response: {str(data)[:300]}"
        raise RuntimeError(f"Freeeに紐づく事業所が見つかりません ({detail})")

    # product_linkage は API 連携用の限定ロールでマスタ取得不可のため後回し
    def _role_priority(company: dict[str, Any]) -> int:
        role = company.get("role", "")
        if role == "admin":
            return 0
        if role == "product_linkage":
            return 2
        return 1

    sorted_companies = sorted(companies, key=_role_priority)
    company_id = sorted_companies[0]["id"]
    _company_id_cache[user_id] = company_id
    return company_id


async def call_freee_api(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    user_id: str = "default",
) -> dict[str, Any]:
    """Freee APIを呼び出す。company_idは自動で取得・付与される。

    Args:
        method: HTTPメソッド（GET / POST / PUT / DELETE）。
        path: APIパス（例: "/api/1/expense_applications"）。
        body: GETの場合はクエリパラメータ、POST/PUTの場合はリクエストボディ。
              company_id は自動付与されるため指定不要。
        user_id: Firestore上のFreeeトークンを参照するユーザーID。

    Returns:
        APIレスポンス（dict）。
    """
    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)

    # LLM がしばしば "line_" を落とす誤り (404) を吸収する
    if path.endswith("/expense_application_templates"):
        _logger.info("Correcting path: %s -> line_templates", path)
        path = path.replace("/expense_application_templates", "/expense_application_line_templates")

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    params = body.copy() if body else {}
    json_body = body.copy() if body else {}

    if method.upper() == "GET":
        params.setdefault("company_id", company_id)
    else:
        json_body.setdefault("company_id", company_id)

    async with httpx.AsyncClient(timeout=30.0) as http:
        url = f"{_FREEE_BASE_URL}{path}"
        if method.upper() == "GET":
            res = await http.get(url, headers=headers, params=params)
        elif method.upper() == "POST":
            res = await http.post(url, headers=headers, json=json_body)
        elif method.upper() == "PUT":
            res = await http.put(url, headers=headers, json=json_body)
        elif method.upper() == "DELETE":
            res = await http.delete(url, headers=headers, params=params)
        else:
            raise ValueError(f"サポートされていないHTTPメソッド: {method}")

        # 権限エラー(401/403)はエージェントが判断してリカバリできるように構造化して返す
        # Freeeは権限不足を 401 (user_do_not_have_permission) で返すことがある
        is_permission_error = res.status_code == 403 or (
            res.status_code == 401 and "user_do_not_have_permission" in res.text
        )
        if is_permission_error:
            _logger.warning(
                "Freee API access denied: %s %s -> %d, response=%s",
                method,
                path,
                res.status_code,
                res.text[:500],
            )
            return {
                "error": "access_denied",
                "status_code": res.status_code,
                "message": (
                    f"このエンドポイントには権限がありません: {method} {path}."
                    " このマスタは取得できないため、text入力フィールドとして扱うか"
                    " 別のアプローチで進めてください。"
                ),
                "detail": res.text[:500],
            }

        # 401/403以外のエラーもログに記録
        if res.status_code >= 400:
            _logger.warning(
                "Freee API error: %s %s -> %d, response=%s",
                method,
                path,
                res.status_code,
                res.text[:500],
            )

        try:
            res.raise_for_status()
        except Exception as e:
            raise RuntimeError(
                f"Freee API呼び出しに失敗しました: {method} {path}"
                f" → {res.status_code} {res.text[:200]}"
            ) from e

        return res.json()
