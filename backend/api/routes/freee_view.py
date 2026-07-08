"""Freee 経費申請の内容をアプリ内で確認するためのプロキシエンドポイント。
Freee アカウントを持たない審査員が登録内容を検証できるようにする。
"""

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from agents.tools.call_freee_api import (
    download_receipt_image,
    get_expense_application,
)

router = APIRouter(prefix="/api/freee", tags=["freee-view"])


@router.get("/expense/{application_id}")
async def view_expense_application(application_id: int) -> dict:
    """Freee 経費申請の詳細を返す (デモモードの共有トークンで取得)。"""
    data = await get_expense_application(application_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"経費申請が見つかりません: {application_id}")
    return data


@router.get("/receipt/{receipt_id}")
async def view_receipt(receipt_id: int) -> Response:
    """Freee ファイルボックスの領収書画像を返す。"""
    result = await download_receipt_image(receipt_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"領収書ファイルが見つかりません: {receipt_id}")
    content, content_type = result
    return Response(content=content, media_type=content_type)
