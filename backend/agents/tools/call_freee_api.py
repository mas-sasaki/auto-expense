from contextvars import ContextVar
from datetime import UTC, datetime
import logging
from typing import Any

from google.cloud import firestore
import httpx

from config import settings

_logger = logging.getLogger(__name__)

# submit-expense のリクエストに紐づいた receipt_id を伝搬させるための ContextVar
current_receipt_id: ContextVar[int | None] = ContextVar("current_receipt_id", default=None)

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


_payment_route_cache: dict[str, int | None] = {}


async def get_expense_application(
    application_id: int | str, user_id: str = "default"
) -> dict[str, Any] | None:
    """Freee 経費申請の詳細を取得する。"""
    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)
    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=30.0) as http:
        r = await http.get(
            f"{_FREEE_BASE_URL}/api/1/expense_applications/{application_id}",
            headers=headers,
            params={"company_id": company_id},
        )
    if r.status_code != 200:
        _logger.warning("expense_application 取得失敗: %d %s", r.status_code, r.text[:200])
        return None
    return r.json().get("expense_application")


async def attach_receipt_to_expense_application(
    application_id: int | str,
    receipt_id: int,
    user_id: str = "default",
) -> bool:
    """既存の経費申請の purchase_lines[0] に receipt_id を PUT で紐付ける。
    既存明細を保持したまま receipt_id を追加する。
    """
    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)

    # 1. 現在の詳細を取得
    current = await get_expense_application(application_id, user_id)
    if current is None:
        _logger.warning("attach_receipt: 経費申請 %s の取得に失敗", application_id)
        return False

    # 2. purchase_lines を PUT 形式で構築 (id を保持して更新扱いにする)
    purchase_lines_put: list[dict[str, Any]] = []
    for i, pl in enumerate(current.get("purchase_lines", []) or []):
        pl_put: dict[str, Any] = {
            "id": pl.get("id"),
            "transaction_date": pl.get("transaction_date"),
        }
        # 最初の行に receipt_id を紐付け (既存があればそのまま)
        if i == 0:
            pl_put["receipt_id"] = pl.get("receipt_id") or receipt_id
        elif pl.get("receipt_id"):
            pl_put["receipt_id"] = pl["receipt_id"]
        # expense_application_lines も id 付きで保持
        eal_put: list[dict[str, Any]] = []
        for eal in pl.get("expense_application_lines", []) or []:
            eal_put.append(
                {
                    k: v
                    for k, v in {
                        "id": eal.get("id"),
                        "description": eal.get("description"),
                        "amount": eal.get("amount"),
                        "expense_application_line_template_id": eal.get(
                            "expense_application_line_template_id"
                        ),
                    }.items()
                    if v is not None
                }
            )
        if eal_put:
            pl_put["expense_application_lines"] = eal_put
        purchase_lines_put.append(pl_put)

    body: dict[str, Any] = {
        "company_id": company_id,
        "title": current.get("title"),
        "purchase_lines": purchase_lines_put,
    }
    if current.get("issue_date"):
        body["issue_date"] = current["issue_date"]
    if current.get("section_id"):
        body["section_id"] = current["section_id"]

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=30.0) as http:
        r = await http.put(
            f"{_FREEE_BASE_URL}/api/1/expense_applications/{application_id}",
            headers=headers,
            json=body,
        )
    if r.status_code not in (200, 201):
        _logger.warning("attach_receipt PUT 失敗: %d %s", r.status_code, r.text[:300])
        return False
    _logger.warning(
        "attach_receipt: %s に receipt_id=%s を紐付けました", application_id, receipt_id
    )
    return True


async def download_receipt_image(
    receipt_id: int | str, user_id: str = "default"
) -> tuple[bytes, str] | None:
    """Freee ファイルボックスの領収書画像をダウンロードする。
    Returns: (bytes, content_type) or None
    """
    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)
    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=60.0) as http:
        r = await http.get(
            f"{_FREEE_BASE_URL}/api/1/receipts/{receipt_id}/download",
            headers=headers,
            params={"company_id": company_id},
        )
    if r.status_code != 200:
        _logger.warning("receipt download 失敗: %d %s", r.status_code, r.text[:200])
        return None
    content_type = r.headers.get("content-type", "application/octet-stream")
    return r.content, content_type


async def upload_receipt_to_freee(
    image_bytes: bytes,
    mime_type: str,
    filename: str = "receipt.jpg",
    partner_name: str | None = None,
    issue_date: str | None = None,
    amount: int | None = None,
    user_id: str = "default",
) -> int | None:
    """領収書画像を Freee ファイルボックスにアップロードし、receipt_id を返す。
    失敗時は None。
    """
    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)

    headers = {"Authorization": f"Bearer {access_token}"}
    data: dict[str, Any] = {
        "company_id": str(company_id),
        "document_type": "receipt",
    }
    if partner_name:
        data["receipt_metadatum_partner_name"] = partner_name[:255]
    if issue_date:
        data["receipt_metadatum_issue_date"] = issue_date
    if amount is not None:
        data["receipt_metadatum_amount"] = str(amount)

    files = {"receipt": (filename, image_bytes, mime_type)}

    async with httpx.AsyncClient(timeout=60.0) as http:
        r = await http.post(
            f"{_FREEE_BASE_URL}/api/1/receipts",
            headers=headers,
            data=data,
            files=files,
        )
    if r.status_code not in (200, 201):
        _logger.warning("Freee receipts upload 失敗: %d %s", r.status_code, r.text[:300])
        return None

    body = r.json()
    receipt = body.get("receipt") or body
    receipt_id = receipt.get("id") if isinstance(receipt, dict) else None
    _logger.info("Freee receipt_id=%s でアップロード完了", receipt_id)
    return receipt_id


def _convert_expense_to_payment_body(body: dict[str, Any]) -> dict[str, Any]:
    """expense_applications 形式のボディを payment_requests 形式に変換する。"""
    result: dict[str, Any] = {
        "company_id": body.get("company_id"),
        "title": body.get("title", "経費申請"),
        "draft": True,
    }
    if "issue_date" in body:
        result["issue_date"] = body["issue_date"]
    if "description" in body:
        result["description"] = body["description"]

    # purchase_lines[].expense_application_lines[] → payment_request_lines[]
    pr_lines: list[dict[str, Any]] = []
    for pl in body.get("purchase_lines", []) or []:
        transaction_date = pl.get("transaction_date")
        for eal in pl.get("expense_application_lines", []) or []:
            line: dict[str, Any] = {
                "amount": eal.get("amount", 0),
            }
            if eal.get("description"):
                line["description"] = eal["description"]
            if transaction_date and "issue_date" not in result:
                result["issue_date"] = transaction_date
            pr_lines.append(line)

    # 空なら 1件のダミーを入れておく (必須のため)
    if not pr_lines:
        pr_lines.append({"amount": 0, "description": body.get("title", "経費")})
    result["payment_request_lines"] = pr_lines

    # 最上位の section_id は line に配る (payment_requests では明細レベル)
    section_id = body.get("section_id")
    if section_id:
        for line in result["payment_request_lines"]:
            line.setdefault("section_id", section_id)

    return result


async def _get_payment_approval_route_id(
    access_token: str, company_id: int, user_id: str = "default"
) -> int | None:
    """PaymentRequest をサポートする申請経路IDを取得する。"""
    if user_id in _payment_route_cache:
        return _payment_route_cache[user_id]

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=30.0) as http:
        r = await http.get(
            f"{_FREEE_BASE_URL}/api/1/approval_flow_routes",
            headers=headers,
            params={"company_id": company_id, "usage": "PaymentRequest"},
        )
    if r.status_code != 200:
        _logger.warning("PaymentRequest routes 取得失敗: %d", r.status_code)
        return None
    routes = r.json().get("approval_flow_routes", [])
    _logger.warning(
        "PaymentRequest 対応の申請経路 %d件: %s",
        len(routes),
        [{"id": ro.get("id"), "name": ro.get("name")} for ro in routes],
    )
    if not routes:
        _payment_route_cache[user_id] = None
        return None
    # default_route があればそれ、なければシステム定義の「指定なし」を優先
    for route in routes:
        if route.get("default_route"):
            _payment_route_cache[user_id] = route["id"]
            return route["id"]
    for route in routes:
        if route.get("name") == "指定なし":
            _payment_route_cache[user_id] = route["id"]
            return route["id"]
    _payment_route_cache[user_id] = routes[0]["id"]
    return routes[0]["id"]


async def prefetch_masters(user_id: str = "default") -> dict[str, Any]:
    """経費申請でよく使うマスタ (sections, expense_application_line_templates) を
    並列で事前取得する。エージェントに渡すことで API 呼び出しループを短縮する。
    """
    import asyncio

    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)

    headers = {"Authorization": f"Bearer {access_token}"}

    async def _get(path: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=30.0) as http:
            r = await http.get(
                f"{_FREEE_BASE_URL}{path}",
                headers=headers,
                params={"company_id": company_id},
            )
            if r.status_code == 200:
                return r.json()
            return {"error": r.status_code, "body": r.text[:300]}

    sections_data, templates_data = await asyncio.gather(
        _get("/api/1/sections"),
        _get("/api/1/expense_application_line_templates"),
    )

    return {
        "company_id": company_id,
        "sections": sections_data.get("sections", []) if "error" not in sections_data else [],
        "expense_application_line_templates": templates_data.get(
            "expense_application_line_templates", []
        )
        if "error" not in templates_data
        else [],
    }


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

    # POST /api/1/expense_applications で LLM が生成したボディを正規化する
    if method.upper() == "POST" and path.endswith("/expense_applications"):
        import json as _json

        _logger.warning(
            "expense_applications POST 入力 body: %s",
            _json.dumps(json_body, ensure_ascii=False)[:1200],
        )
        # nested を flatten
        if "expense_application" in json_body and isinstance(
            json_body["expense_application"], dict
        ):
            nested = json_body.pop("expense_application")
            for k, v in nested.items():
                json_body[k] = v
            _logger.warning("Flattened nested expense_application body")

        # LLM が推測してくる route/approver は除去 (draftなら未指定でFreee自動選択)
        json_body.pop("approval_flow_route_id", None)
        json_body.pop("approver_id", None)

        # 下書きで登録
        json_body["draft"] = True

        # receipt_id を purchase_lines[0] に強制注入 (LLMが忘れがち)
        receipt_id_ctx = current_receipt_id.get()
        if receipt_id_ctx and isinstance(json_body.get("purchase_lines"), list):
            for pl in json_body["purchase_lines"]:
                if isinstance(pl, dict) and not pl.get("receipt_id"):
                    pl["receipt_id"] = receipt_id_ctx
                    _logger.warning("purchase_lines に receipt_id=%s を注入", receipt_id_ctx)
                    break

        _logger.warning(
            "expense_applications POST 送信直前 body: %s",
            _json.dumps(json_body, ensure_ascii=False)[:1200],
        )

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
