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
    """ユーザーのデフォルト事業所IDを取得する。

    キャッシュ階層:
    1. プロセス内メモリ (`_company_id_cache`) — 最速
    2. Firestore の `freee_tokens/{user_id}.company_id` — 再起動やインスタンス跨ぎでも共有
    3. Freee API `/api/1/companies` — 初回のみ。以降は永続キャッシュに保存される

    role が `product_linkage` の事業所はマスタ取得APIに権限がないため、
    admin/full 権限の事業所を優先的に選択する。
    """
    # 1. メモリキャッシュ
    if user_id in _company_id_cache:
        return _company_id_cache[user_id]

    db = _get_db()
    token_doc_ref = db.collection("freee_tokens").document(user_id)

    # 2. Firestore に保存済みの company_id
    doc = await token_doc_ref.get()
    if doc.exists:
        data = doc.to_dict() or {}
        saved_company_id = data.get("company_id")
        if isinstance(saved_company_id, int):
            _company_id_cache[user_id] = saved_company_id
            return saved_company_id

    # 3. Freee API から取得
    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=30.0) as http:
        res = await http.get(f"{_FREEE_BASE_URL}/api/1/companies", headers=headers)
        res.raise_for_status()
        api_data = res.json()

    companies = api_data.get("companies", [])
    if not companies:
        detail = f"keys: {list(api_data.keys())}, response: {str(api_data)[:300]}"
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

    # 両方のキャッシュ層に保存
    _company_id_cache[user_id] = company_id
    await token_doc_ref.update({"company_id": company_id})

    return company_id


_DEFAULT_EXPENSE_CATEGORIES = [
    {"name": "交通費", "account_keywords": ["旅費交通費", "交通費"]},
    {"name": "宿泊費", "account_keywords": ["旅費交通費", "宿泊費"]},
    {"name": "会議費", "account_keywords": ["会議費"]},
    {"name": "消耗品費", "account_keywords": ["消耗品費"]},
    {"name": "通信費", "account_keywords": ["通信費"]},
    {"name": "その他経費", "account_keywords": ["雑費", "その他"]},
]


async def _bootstrap_expense_categories(
    access_token: str,
    company_id: int,
) -> int:
    """経費科目マスタが空のときにデフォルトを自動作成する。

    Returns:
        作成した件数。
    """
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=30.0) as http:
        # 勘定科目マスタ取得
        r_acc = await http.get(
            f"{_FREEE_BASE_URL}/api/1/account_items",
            headers=headers,
            params={"company_id": company_id},
        )
        if r_acc.status_code != 200:
            _logger.warning("account_items 取得失敗: %d", r_acc.status_code)
            return 0
        account_items = r_acc.json().get("account_items", [])

        def _find_account_id(keywords: list[str]) -> int | None:
            for kw in keywords:
                for a in account_items:
                    if kw in a.get("name", ""):
                        return a["id"]
            # 見つからなければ最初の available な勘定科目
            for a in account_items:
                if a.get("available"):
                    return a["id"]
            return None

        created = 0
        for cat in _DEFAULT_EXPENSE_CATEGORIES:
            account_id = _find_account_id(cat["account_keywords"])
            if account_id is None:
                continue
            payload = {
                "company_id": company_id,
                "name": cat["name"],
                "account_item_id": account_id,
                "tax_code": 0,  # 対象外
            }
            r_post = await http.post(
                f"{_FREEE_BASE_URL}/api/1/expense_application_line_templates",
                headers=headers,
                json=payload,
            )
            if r_post.status_code in (200, 201):
                created += 1
            else:
                _logger.warning(
                    "経費科目 '%s' 作成失敗: %d %s",
                    cat["name"],
                    r_post.status_code,
                    r_post.text[:200],
                )
    _logger.info("経費科目を %d 件 bootstrap しました", created)
    return created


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

        result = res.json()

        # 経費科目マスタが空なら自動 bootstrap して再取得
        if (
            method.upper() == "GET"
            and path.endswith("/expense_application_line_templates")
            and isinstance(result, dict)
            and not result.get("expense_application_line_templates")
        ):
            _logger.info("経費科目マスタが空。bootstrap を試みる")
            created = await _bootstrap_expense_categories(access_token, company_id)
            if created > 0:
                # 再取得
                r_retry = await http.get(url, headers=headers, params=params)
                if r_retry.status_code == 200:
                    result = r_retry.json()

        return result
