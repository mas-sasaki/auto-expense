import json
import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile

from agents.expense_agent import analyze_receipt_with_gemini, run_expense_agent
from agents.tools.call_freee_api import prefetch_masters
from models.expense import (
    AnalyzeReceiptResponse,
    SubmitExpenseRequest,
    SubmitExpenseResponse,
)
from services.job_service import new_job, save_job, update_job

router = APIRouter(prefix="/api", tags=["receipt"])

_ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic"}


@router.post("/analyze-receipt", response_model=AnalyzeReceiptResponse)
async def analyze_receipt(
    file: UploadFile, background_tasks: BackgroundTasks
) -> AnalyzeReceiptResponse:
    if file.content_type not in _ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"サポートされていないファイル形式です: {file.content_type}",
        )

    job_id = str(uuid.uuid4())
    job_data = new_job(job_id)
    await save_job(job_id, job_data)

    image_bytes = await file.read()
    mime_type = file.content_type or "image/jpeg"

    background_tasks.add_task(_process_receipt, job_id, image_bytes, mime_type)

    return AnalyzeReceiptResponse(job_id=job_id, status="processing")


async def _process_receipt(job_id: str, image_bytes: bytes, mime_type: str) -> None:
    try:
        # Gemini解析とマスタ取得を並列実行
        import asyncio

        extracted, masters = await asyncio.gather(
            analyze_receipt_with_gemini(image_bytes, mime_type),
            prefetch_masters(),
        )

        sections_options = [
            {"value": str(s["id"]), "label": s["name"]}
            for s in masters.get("sections", [])
            if s.get("available", True)
        ]
        account_options = [
            {"value": str(a["id"]), "label": a["name"]}
            for a in masters.get("account_items", [])
            if a.get("available", True)
        ][:100]  # 大量にあると context を圧迫するため上位100件

        message = f"""
        領収書から以下の情報が抽出されました。支払依頼として処理してください。

        抽出データ:
        {extracted}

        ## 事前取得済みマスタ (これらを使うこと、追加のGET呼び出し不要)

        部門 (section options):
        {json.dumps(sections_options, ensure_ascii=False)}

        勘定科目 (account_item options, 上位100件):
        {json.dumps(account_options, ensure_ascii=False)}

        company_id: {masters.get("company_id")}
        """

        result = await run_expense_agent(message, session_id=job_id)

        await update_job(
            job_id,
            {
                "status": result.get("status", "failed"),
                "result": result.get("extracted_data", extracted),
                "missing_fields": result.get("missing_fields", []),
                "warnings": result.get("warnings", []),
                "error_message": result.get("message")
                if result.get("status") == "failed"
                else None,
            },
        )
    except Exception as e:
        await update_job(
            job_id,
            {
                "status": "failed",
                "error_message": str(e),
            },
        )


@router.post("/submit-expense", response_model=SubmitExpenseResponse)
async def submit_expense(req: SubmitExpenseRequest) -> SubmitExpenseResponse:
    message = f"""
    以下のデータで経費申請をFreeeに登録してください。

    ジョブID: {req.job_id}
    追加データ（ユーザー入力）: {req.user_data}

    Freee API仕様を確認してから登録してください。
    """

    try:
        result = await run_expense_agent(message, session_id=req.job_id)

        if result.get("status") == "failed":
            raise HTTPException(status_code=500, detail=result.get("message", "登録に失敗しました"))

        freee_id = result.get("freee_id")
        freee_url = None
        if freee_id:
            # 支払依頼として登録される (テスト事業所制限のため)
            freee_url = f"https://p.secure.freee.co.jp/#/payment_requests/{freee_id}"

        return SubmitExpenseResponse(
            success=True,
            freee_expense_id=freee_id,
            freee_url=freee_url,
            message=result.get("message", "経費申請を登録しました"),
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
