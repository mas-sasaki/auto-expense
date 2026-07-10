"""管理系エンドポイント。Freee マスタの一括投入など。"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
import httpx

from agents.tools.call_freee_api import _get_access_token, _get_company_id

_logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])

_FREEE_BASE = "https://api.freee.co.jp"

# コンテナ内 (backend/) からの相対パス。docs/ は同階層に COPY される。
_DEFS_PATH = Path(__file__).resolve().parent.parent.parent / "docs" / "freee-expense-templates.json"


async def _fetch_json(client: httpx.AsyncClient, url: str, token: str) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    r = await client.get(url, headers=headers)
    r.raise_for_status()
    return r.json()


async def _fetch_all_templates(
    client: httpx.AsyncClient, company_id: int, token: str
) -> list[dict[str, Any]]:
    """経費科目テンプレートを全ページ取得する (limit=100 でループ)。"""
    all_items: list[dict[str, Any]] = []
    offset = 0
    limit = 100
    while True:
        data = await _fetch_json(
            client,
            f"{_FREEE_BASE}/api/1/expense_application_line_templates"
            f"?company_id={company_id}&offset={offset}&limit={limit}",
            token,
        )
        items = data.get("expense_application_line_templates", [])
        all_items.extend(items)
        if len(items) < limit:
            break
        offset += limit
    return all_items


@router.post("/register-expense-templates")
async def register_expense_templates(user_id: str = "default") -> dict[str, Any]:
    """docs/freee-expense-templates.json に定義された経費科目を Freee に一括登録する。

    - 勘定科目 (account_items) は Freee 側に既存の前提
    - 税区分は `tax_display` の文字列を Freee の `taxes.name_ja` と照合してコードを解決
    - 既存の経費科目 (name 完全一致) はスキップ
    """
    if not _DEFS_PATH.exists():
        raise HTTPException(status_code=500, detail=f"定義ファイルが見つかりません: {_DEFS_PATH}")

    with _DEFS_PATH.open() as f:
        defs = json.load(f)

    token = await _get_access_token(user_id)
    company_id = await _get_company_id(token, user_id)

    async with httpx.AsyncClient(timeout=60.0) as client:
        # マスタを並列取得
        import asyncio

        account_items_data, taxes_data, existing = await asyncio.gather(
            _fetch_json(
                client,
                f"{_FREEE_BASE}/api/1/account_items?company_id={company_id}",
                token,
            ),
            _fetch_json(
                client,
                f"{_FREEE_BASE}/api/1/taxes/companies/{company_id}",
                token,
            ),
            _fetch_all_templates(client, company_id, token),
        )

        account_items = account_items_data.get("account_items", [])
        taxes = taxes_data.get("taxes", [])

        ai_by_name = {ai["name"]: ai["id"] for ai in account_items}
        tax_by_display = {t["name_ja"]: t["code"] for t in taxes if t.get("name_ja") is not None}
        tax_by_display.update({t["name"]: t["code"] for t in taxes if t.get("name") is not None})
        existing_names = {e["name"] for e in existing}

        results: list[dict[str, Any]] = []
        created = 0
        skipped = 0
        failed = 0

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        for entry in defs:
            name = entry["name"]
            ai_name = entry["account_item"]
            tax_display = entry["tax_display"]
            description = entry.get("description", "")
            required_receipt = entry.get("required_receipt", False)

            if name in existing_names:
                results.append({"name": name, "status": "skipped_existing"})
                skipped += 1
                continue

            ai_id = ai_by_name.get(ai_name)
            if ai_id is None:
                results.append(
                    {
                        "name": name,
                        "status": "failed",
                        "reason": f"account_item '{ai_name}' not found",
                    }
                )
                failed += 1
                continue

            tax_code = tax_by_display.get(tax_display)
            if tax_code is None:
                results.append(
                    {
                        "name": name,
                        "status": "failed",
                        "reason": f"tax '{tax_display}' not found",
                    }
                )
                failed += 1
                continue

            body = {
                "name": name,
                "company_id": company_id,
                "account_item_id": ai_id,
                "tax_code": tax_code,
                "description": description,
                "required_receipt": required_receipt,
            }

            r = await client.post(
                f"{_FREEE_BASE}/api/1/expense_application_line_templates",
                headers=headers,
                json=body,
            )
            if r.status_code in (200, 201):
                new_id = r.json().get("expense_application_line_template", {}).get("id")
                results.append({"name": name, "status": "created", "id": new_id})
                created += 1
            else:
                _logger.warning(
                    "経費科目作成失敗 name=%s status=%d body=%s",
                    name,
                    r.status_code,
                    r.text[:300],
                )
                results.append(
                    {
                        "name": name,
                        "status": "failed",
                        "reason": f"HTTP {r.status_code}: {r.text[:200]}",
                    }
                )
                failed += 1

    return {
        "summary": {
            "total": len(defs),
            "created": created,
            "skipped": skipped,
            "failed": failed,
        },
        "results": results,
    }


@router.post("/dedupe-expense-templates")
async def dedupe_expense_templates(
    dry_run: bool = True, user_id: str = "default"
) -> dict[str, Any]:
    """重複する経費科目テンプレート (name 完全一致) を削除する。

    - 同じ name のうち **最小の id を残し**、それ以外を DELETE
    - `dry_run=true` (デフォルト) では削除せず削除対象一覧のみ返す
    - `dry_run=false` で実際に削除実行

    使用例:
        curl -X POST "https://.../api/admin/dedupe-expense-templates?dry_run=false"
    """
    token = await _get_access_token(user_id)
    company_id = await _get_company_id(token, user_id)

    async with httpx.AsyncClient(timeout=60.0) as client:
        all_templates = await _fetch_all_templates(client, company_id, token)

        # name ごとにグループ化
        by_name: dict[str, list[dict[str, Any]]] = {}
        for t in all_templates:
            by_name.setdefault(t["name"], []).append(t)

        to_delete: list[dict[str, Any]] = []
        for name, group in by_name.items():
            if len(group) <= 1:
                continue
            group_sorted = sorted(group, key=lambda x: x["id"])
            keep = group_sorted[0]
            for dup in group_sorted[1:]:
                to_delete.append(
                    {
                        "name": name,
                        "delete_id": dup["id"],
                        "keep_id": keep["id"],
                    }
                )

        deleted = 0
        failed_deletes: list[dict[str, Any]] = []

        if not dry_run and to_delete:
            headers = {"Authorization": f"Bearer {token}"}
            for target in to_delete:
                r = await client.delete(
                    f"{_FREEE_BASE}/api/1/expense_application_line_templates/{target['delete_id']}"
                    f"?company_id={company_id}",
                    headers=headers,
                )
                if r.status_code in (200, 204):
                    deleted += 1
                else:
                    failed_deletes.append(
                        {
                            "name": target["name"],
                            "delete_id": target["delete_id"],
                            "reason": f"HTTP {r.status_code}: {r.text[:150]}",
                        }
                    )

    return {
        "summary": {
            "total_templates": len(all_templates),
            "unique_names": len(by_name),
            "duplicates_found": len(to_delete),
            "deleted": deleted,
            "failed_deletes": len(failed_deletes),
            "dry_run": dry_run,
        },
        "to_delete": to_delete,
        "failed_deletes": failed_deletes,
    }
