from typing import Any

import httpx

from config import settings

_FREEE_API_BASE = "https://api.freee.co.jp"


class FreeeClient:
    def __init__(self, access_token: str) -> None:
        self._access_token = access_token
        self._headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

    async def get_companies(self) -> list[dict[str, Any]]:
        async with httpx.AsyncClient() as client:
            res = await client.get(
                f"{_FREEE_API_BASE}/api/1/companies",
                headers=self._headers,
            )
            res.raise_for_status()
            return res.json().get("companies", [])

    async def get_expense_applications(self, company_id: int) -> list[dict[str, Any]]:
        async with httpx.AsyncClient() as client:
            res = await client.get(
                f"{_FREEE_API_BASE}/api/1/expense_applications",
                headers=self._headers,
                params={"company_id": company_id},
            )
            res.raise_for_status()
            return res.json().get("expense_applications", [])

    async def create_expense_application(
        self, company_id: int, data: dict[str, Any]
    ) -> dict[str, Any]:
        payload = {"company_id": company_id, **data}
        async with httpx.AsyncClient() as client:
            res = await client.post(
                f"{_FREEE_API_BASE}/api/1/expense_applications",
                headers=self._headers,
                json={"expense_application": payload},
            )
            res.raise_for_status()
            return res.json().get("expense_application", {})

    async def get_approval_requests(self, company_id: int) -> list[dict[str, Any]]:
        async with httpx.AsyncClient() as client:
            res = await client.get(
                f"{_FREEE_API_BASE}/api/1/approval_requests",
                headers=self._headers,
                params={"company_id": company_id},
            )
            res.raise_for_status()
            return res.json().get("approval_requests", [])

    async def create_approval_request(
        self, company_id: int, data: dict[str, Any]
    ) -> dict[str, Any]:
        payload = {"company_id": company_id, **data}
        async with httpx.AsyncClient() as client:
            res = await client.post(
                f"{_FREEE_API_BASE}/api/1/approval_requests",
                headers=self._headers,
                json={"approval_request": payload},
            )
            res.raise_for_status()
            return res.json().get("approval_request", {})


def get_oauth_authorization_url(redirect_uri: str, state: str) -> str:
    # scope パラメータは指定しない。Freee 開発者コンソールで登録した
    # アプリの権限が自動的に適用される (指定するとむしろ read-only に
    # 制限される事象があった)。
    # prompt=select_company: Freee 公式の Webアプリ認証用URL で指定されている値。
    # 認可時に事業所選択画面を表示し、選択した事業所がアプリの利用事業所として
    # 登録される。下書きアプリ (利用事業所=0) でも認可可能になる。
    return (
        f"https://accounts.secure.freee.co.jp/public_api/authorize"
        f"?client_id={settings.freee_client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&response_type=code"
        f"&state={state}"
        f"&prompt=select_company"
    )


async def exchange_code_for_token(code: str, redirect_uri: str) -> dict[str, Any]:
    async with httpx.AsyncClient() as client:
        res = await client.post(
            "https://accounts.secure.freee.co.jp/public_api/token",
            data={
                "grant_type": "authorization_code",
                "client_id": settings.freee_client_id,
                "client_secret": settings.freee_client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
        res.raise_for_status()
        return res.json()
