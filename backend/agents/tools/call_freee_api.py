import asyncio
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from datetime import UTC, datetime
import logging
import random
import re
from typing import Any

from google.cloud import firestore
import httpx

from config import settings

_logger = logging.getLogger(__name__)

# エージェントが `call_freee_api` ツール経由で呼び出せる Freee API エンドポイントの
# ホワイトリスト。ここに無いパスは HTTP コールせず即座に構造化エラーで拒否する。
# ブラックリスト方式は LLM の hallucination で無限に穴が空くため、
# ホワイトリスト方式を採用。マスタ系 (sections / templates / taxes / account_items /
# companies / receipts) はコード側で prefetch or upload するため、エージェントが
# 直接 GET する必要はない。
#
# 各要素は (METHOD, str or re.Pattern) のタプル。str は完全一致、Pattern はマッチ。
_ALLOWED_AGENT_ENDPOINTS: list[tuple[str, str | re.Pattern[str]]] = [
    ("POST", "/api/1/expense_applications"),
    ("GET", re.compile(r"^/api/1/expense_applications/\d+$")),
    ("PUT", re.compile(r"^/api/1/expense_applications/\d+$")),
]


def _is_endpoint_allowed(method: str, path: str) -> bool:
    """エージェントが呼び出そうとしているエンドポイントがホワイトリストにあるか判定。"""
    method_upper = method.upper()
    path_only = path.split("?", 1)[0]
    for allowed_method, pattern in _ALLOWED_AGENT_ENDPOINTS:
        if allowed_method != method_upper:
            continue
        if isinstance(pattern, str):
            if pattern == path_only:
                return True
        elif pattern.match(path_only):
            return True
    return False


# Freee API のレート制限や一時 5xx に対する retry 設定
_RETRY_MAX_ATTEMPTS = 3
_RETRY_BASE_DELAY_SEC = 1.0
_RETRY_STATUS_CODES = {429, 500, 502, 503, 504}


async def _http_retry(
    call: Callable[[], Awaitable[httpx.Response]],
    *,
    action: str,
    max_attempts: int = _RETRY_MAX_ATTEMPTS,
) -> httpx.Response:
    """指数バックオフ + ジッタで HTTP コールをリトライする。

    - 429 / 5xx とネットワークエラーはリトライ対象
    - 4xx (429 除く) は即座に返す (リトライしても意味がない)
    - 全試行失敗時は最後のレスポンス or 最後の例外を返す/投げる
    """
    last_response: httpx.Response | None = None
    for attempt in range(max_attempts):
        try:
            response = await call()
        except (httpx.NetworkError, httpx.TimeoutException) as e:
            if attempt == max_attempts - 1:
                _logger.warning("%s: network/timeout final: %s", action, e)
                raise
            delay = _RETRY_BASE_DELAY_SEC * (2**attempt) + random.uniform(0, 0.5)  # noqa: S311
            _logger.warning(
                "%s: network/timeout (attempt %d/%d), retrying in %.2fs: %s",
                action,
                attempt + 1,
                max_attempts,
                delay,
                e,
            )
            await asyncio.sleep(delay)
            continue

        last_response = response
        if response.status_code not in _RETRY_STATUS_CODES:
            return response
        if attempt == max_attempts - 1:
            _logger.warning(
                "%s: status %d final after %d attempts",
                action,
                response.status_code,
                max_attempts,
            )
            return response
        delay = _RETRY_BASE_DELAY_SEC * (2**attempt) + random.uniform(0, 0.5)  # noqa: S311
        _logger.warning(
            "%s: status %d (attempt %d/%d), retrying in %.2fs",
            action,
            response.status_code,
            attempt + 1,
            max_attempts,
            delay,
        )
        await asyncio.sleep(delay)

    # 到達しない想定だが型のため
    assert last_response is not None
    return last_response


# submit-expense のリクエストに紐づいた receipt_id を伝搬させるための ContextVar。
# 複数画像アップロード対応のため list で保持し、purchase_lines[i].receipt_id に
# i 番目の値をマッピングする。単一画像の場合は要素 1 のリスト。
# ContextVar のデフォルトに mutable list を渡すと B039 なので None を挟む。
current_receipt_ids: ContextVar[list[int] | None] = ContextVar("current_receipt_ids", default=None)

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
        r = await _http_retry(
            lambda: http.put(
                f"{_FREEE_BASE_URL}/api/1/expense_applications/{application_id}",
                headers=headers,
                json=body,
            ),
            action=f"PUT /api/1/expense_applications/{application_id} (attach_receipt)",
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
        r = await _http_retry(
            lambda: http.post(
                f"{_FREEE_BASE_URL}/api/1/receipts",
                headers=headers,
                data=data,
                files=files,
            ),
            action="POST /api/1/receipts (upload_receipt_to_freee)",
        )
    if r.status_code not in (200, 201):
        _logger.warning("Freee receipts upload 失敗: %d %s", r.status_code, r.text[:300])
        return None

    body = r.json()
    receipt = body.get("receipt") or body
    receipt_id = receipt.get("id") if isinstance(receipt, dict) else None
    _logger.info("Freee receipt_id=%s でアップロード完了", receipt_id)
    return receipt_id


async def delete_receipt_from_freee(receipt_id: int, user_id: str = "default") -> bool:
    """Freee ファイルボックスから受領書を削除する (ロールバック用)。

    経費申請作成が失敗した際に、既に Freee に上げた証憑を残さないように削除する。
    """
    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)
    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=30.0) as http:
        r = await _http_retry(
            lambda: http.delete(
                f"{_FREEE_BASE_URL}/api/1/receipts/{receipt_id}",
                headers=headers,
                params={"company_id": company_id},
            ),
            action=f"DELETE /api/1/receipts/{receipt_id}",
        )
    if r.status_code in (200, 204):
        _logger.info("receipt %d を Freee から削除しました", receipt_id)
        return True
    _logger.warning("receipt %d 削除失敗: %d %s", receipt_id, r.status_code, r.text[:200])
    return False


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

    expense_application_line_templates は Freee API がページネーション (デフォルト
    limit=20, 最大 100) のため、全件取得するには offset で追加ページを取る必要がある。
    """
    import asyncio

    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)

    headers = {"Authorization": f"Bearer {access_token}"}

    async def _get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        p = {"company_id": company_id}
        if params:
            p.update(params)
        async with httpx.AsyncClient(timeout=30.0) as http:
            r = await http.get(
                f"{_FREEE_BASE_URL}{path}",
                headers=headers,
                params=p,
            )
            if r.status_code == 200:
                return r.json()
            return {"error": r.status_code, "body": r.text[:300]}

    async def _get_all_templates() -> list[dict[str, Any]]:
        all_items: list[dict[str, Any]] = []
        offset = 0
        limit = 100
        while True:
            data = await _get(
                "/api/1/expense_application_line_templates",
                {"offset": offset, "limit": limit},
            )
            if "error" in data:
                break
            items = data.get("expense_application_line_templates", [])
            all_items.extend(items)
            if len(items) < limit:
                break
            offset += limit
        return all_items

    sections_data, templates = await asyncio.gather(
        _get("/api/1/sections"),
        _get_all_templates(),
    )

    return {
        "company_id": company_id,
        "sections": sections_data.get("sections", []) if "error" not in sections_data else [],
        "expense_application_line_templates": templates,
    }


async def call_freee_api(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    user_id: str = "default",
) -> dict[str, Any]:
    """Freee APIを呼び出す。ホワイトリストに載っているエンドポイントのみ呼び出せる。

    許可されているエンドポイント:
      - POST /api/1/expense_applications  (経費申請の作成)
      - GET  /api/1/expense_applications/{id}  (経費申請の詳細取得)
      - PUT  /api/1/expense_applications/{id}  (経費申請の更新)

    それ以外は Freee API に飛ばさず、構造化エラーで即座に拒否する。
    マスタ (sections / templates / taxes / companies 等) は事前取得済で
    メッセージに埋め込まれているため、エージェントが呼ぶ必要はない。

    Args:
        method: HTTPメソッド。
        path: APIパス。
        body: POST/PUTの場合はリクエストボディ、GETの場合はクエリパラメータ。
              company_id は自動付与されるため指定不要。
        user_id: Firestore上のFreeeトークンを参照するユーザーID。

    Returns:
        APIレスポンス (dict) or 拒否時は {"error": "endpoint_not_allowed", ...}
    """
    # ホワイトリスト検証 (HTTP コール前に拒否)
    if not _is_endpoint_allowed(method, path):
        allowed_summary = ", ".join(
            f"{m} {p.pattern if isinstance(p, re.Pattern) else p}"
            for m, p in _ALLOWED_AGENT_ENDPOINTS
        )
        _logger.warning("call_freee_api: endpoint not allowed: %s %s", method, path)
        return {
            "error": "endpoint_not_allowed",
            "message": (
                f"{method} {path} はエージェントから呼び出しを許可されていない"
                " エンドポイントです。マスタ情報 (sections / expense_application_line_templates /"
                " account_items / taxes / companies 等) は事前取得済でメッセージに埋め込み済です。"
                f" 呼び出せるのは以下のみ: {allowed_summary}"
            ),
        }

    access_token = await _get_access_token(user_id)
    company_id = await _get_company_id(access_token, user_id)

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

        # 必須フィールドの早期バリデーション (無限ループ防止)
        # LLM が空ボディで呼んでくるケースがあるため、Freee に飛ばす前に catch。
        missing_required: list[str] = []
        if not json_body.get("title"):
            missing_required.append("title")
        pls = json_body.get("purchase_lines")
        if not isinstance(pls, list) or len(pls) == 0:
            missing_required.append("purchase_lines (最低 1 件)")
        else:
            for i, pl in enumerate(pls):
                if not isinstance(pl, dict):
                    missing_required.append(f"purchase_lines[{i}] (dict でない)")
                    continue
                if not pl.get("transaction_date"):
                    missing_required.append(f"purchase_lines[{i}].transaction_date")
                eals = pl.get("expense_application_lines")
                if not isinstance(eals, list) or len(eals) == 0:
                    missing_required.append(
                        f"purchase_lines[{i}].expense_application_lines (最低 1 件)"
                    )
        if missing_required:
            _logger.warning(
                "expense_applications POST early-reject: missing %s",
                missing_required,
            )
            return {
                "error": "invalid_body",
                "status_code": 400,
                "message": (
                    "POST /api/1/expense_applications のリクエストボディに必須項目が"
                    f" ありません: {', '.join(missing_required)}。"
                    " title・purchase_lines[].transaction_date・"
                    "purchase_lines[].expense_application_lines[] は必須です。"
                    " 領収書の抽出情報から body を組み立て直してから、"
                    "1 回だけ再送信してください。同じ空ボディで再送信しないこと。"
                ),
            }

        # 複数の receipt_id を purchase_lines[i] に順番に強制注入 (LLMが忘れがち)
        # purchase_lines[i] の i 番目に receipt_ids_ctx[i] を割り当てる。
        # 領収書を持たない明細 (日当など) の purchase_line は receipt_id を持たない想定。
        receipt_ids_ctx = current_receipt_ids.get() or []
        if receipt_ids_ctx and isinstance(json_body.get("purchase_lines"), list):
            for i, pl in enumerate(json_body["purchase_lines"]):
                if not isinstance(pl, dict):
                    continue
                if i < len(receipt_ids_ctx) and not pl.get("receipt_id"):
                    pl["receipt_id"] = receipt_ids_ctx[i]
                    _logger.warning(
                        "purchase_lines[%d] に receipt_id=%s を注入",
                        i,
                        receipt_ids_ctx[i],
                    )

        _logger.warning(
            "expense_applications POST 送信直前 body: %s",
            _json.dumps(json_body, ensure_ascii=False)[:1200],
        )

    async with httpx.AsyncClient(timeout=30.0) as http:
        url = f"{_FREEE_BASE_URL}{path}"
        action = f"{method.upper()} {path}"
        if method.upper() == "GET":
            res = await _http_retry(
                lambda: http.get(url, headers=headers, params=params), action=action
            )
        elif method.upper() == "POST":
            res = await _http_retry(
                lambda: http.post(url, headers=headers, json=json_body), action=action
            )
        elif method.upper() == "PUT":
            res = await _http_retry(
                lambda: http.put(url, headers=headers, json=json_body), action=action
            )
        elif method.upper() == "DELETE":
            res = await _http_retry(
                lambda: http.delete(url, headers=headers, params=params), action=action
            )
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

        # 404: エンドポイントが存在しない or リソースが見つからない。
        # エージェントが「その呼び出しは不要だった」と判断して recover できるよう
        # 例外を投げずに構造化エラーで返す。
        if res.status_code == 404:
            return {
                "error": "not_found",
                "status_code": 404,
                "message": (
                    f"{method} {path} は 404 を返しました。"
                    " このエンドポイントは存在しない (or リソースが見つからない) ため、"
                    " 別のアプローチで進めてください。同じ呼び出しをリトライしないこと。"
                ),
                "detail": res.text[:500],
            }

        # POST /api/1/expense_applications で 400 を返した場合は、エージェントが
        # エラー内容を見て修正できるよう構造化エラーで返す
        if res.status_code == 400 and method.upper() == "POST":
            # 「領収書は既に他の経費申請で使用されています」は、前回 submit で申請が
            # 既に作成済のケース。エージェントに retry させても解決しないので明示する。
            if "既に他の経費申請で使用" in res.text or "already used" in res.text.lower():
                return {
                    "error": "receipt_already_used",
                    "status_code": 400,
                    "message": (
                        f"{method} {path} は 400 を返しました。指定した領収書 (receipt_id) は"
                        " 既に別の経費申請で使用されています。前回の submit で経費申請が"
                        " 既に作成された可能性が高いため、**同じ receipt_id で再度 POST しない**"
                        " こと。ユーザーには『既存の経費申請と重複しています』と伝えて、"
                        " status: failed で終了してください。"
                    ),
                    "detail": res.text[:500],
                }
            return {
                "error": "bad_request",
                "status_code": 400,
                "message": (
                    f"{method} {path} は 400 を返しました。リクエストボディに"
                    " 問題がある可能性があります。フィールドを確認してください。"
                    " 同じボディで再度 POST しないこと (必須項目を修正した body で 1 回だけ再送)。"
                ),
                "detail": res.text[:500],
            }

        try:
            res.raise_for_status()
        except Exception as e:
            raise RuntimeError(
                f"Freee API呼び出しに失敗しました: {method} {path}"
                f" → {res.status_code} {res.text[:200]}"
            ) from e

        return res.json()
