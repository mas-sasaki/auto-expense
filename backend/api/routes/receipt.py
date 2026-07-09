import json
import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile

from agents.expense_agent import analyze_receipt_with_gemini, run_expense_agent
from agents.tools.call_freee_api import (
    attach_receipt_to_expense_application,
    current_receipt_id,
    get_expense_application,
    prefetch_masters,
    upload_receipt_to_freee,
)
from models.expense import (
    AnalyzeReceiptResponse,
    SubmitExpenseRequest,
    SubmitExpenseResponse,
)
from services.job_service import new_job, save_job, update_job

_logger = logging.getLogger(__name__)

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
        templates_options = [
            {"value": str(t["id"]), "label": t["name"]}
            for t in masters.get("expense_application_line_templates", [])
        ]

        # ステップ1: 証憑ファイルを Freee ファイルボックスに登録 (必須)
        ext_map = {
            "image/jpeg": "jpg",
            "image/png": "png",
            "image/webp": "webp",
            "image/heic": "heic",
        }
        filename = f"receipt-{job_id[:8]}.{ext_map.get(mime_type, 'jpg')}"
        receipt_id = await upload_receipt_to_freee(
            image_bytes=image_bytes,
            mime_type=mime_type,
            filename=filename,
            partner_name=extracted.get("vendor") if isinstance(extracted, dict) else None,
            issue_date=extracted.get("date") if isinstance(extracted, dict) else None,
            amount=extracted.get("amount") if isinstance(extracted, dict) else None,
        )
        _logger.warning("領収書アップロード結果 job_id=%s receipt_id=%s", job_id, receipt_id)

        # アップロード失敗時は警告を出して経費申請作成には進む
        # (Freee アプリのファイルボックス書き込み権限問題のため、
        # 経費申請本体だけでも登録できるようにする)
        upload_warning: str | None = None
        if receipt_id is None:
            upload_warning = (
                "Freeeファイルボックスへの証憑登録に失敗しました "
                "(アプリ権限の問題)。経費申請は証憑なしで作成します。"
            )
            _logger.warning(upload_warning)
        else:
            # receipt_id をジョブに保存 (submit-expense で参照できるように)
            await update_job(job_id, {"freee_receipt_id": receipt_id})

        message = f"""
        領収書から以下の情報が抽出されました。経費申請として処理してください。

        抽出データ:
        {extracted}

        ## 事前取得済みマスタ (これらを使うこと、追加のGET呼び出し不要)

        部門 (section options):
        {json.dumps(sections_options, ensure_ascii=False)}

        経費科目 (expense_application_line_template options):
        {json.dumps(templates_options, ensure_ascii=False)}

        company_id: {masters.get("company_id")}

        ## Freeeファイルボックスにアップロード済みの領収書
        receipt_id: {receipt_id}
        (このIDを purchase_lines[0].receipt_id に必ず設定してください。
        None の場合は指定不要)
        """

        result = await run_expense_agent(message, session_id=job_id)

        # upload_warning があれば warnings 先頭に追加
        agent_warnings = result.get("warnings", []) or []
        if upload_warning:
            agent_warnings = [upload_warning, *agent_warnings]

        await update_job(
            job_id,
            {
                "status": result.get("status", "failed"),
                "result": result.get("extracted_data", extracted),
                "missing_fields": result.get("missing_fields", []),
                "warnings": agent_warnings,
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
    # 事前アップロード済みの receipt_id をジョブから取得
    from services.job_service import get_job

    job_data = await get_job(req.job_id) or {}
    receipt_id = job_data.get("freee_receipt_id")

    message = f"""
    以下のデータで経費申請をFreeeに登録してください。

    ジョブID: {req.job_id}
    追加データ（ユーザー入力）: {req.user_data}

    ## 領収書ファイルボックスID
    receipt_id: {receipt_id}
    (必ず purchase_lines[0].receipt_id にこの値を設定すること。
    None の場合は指定不要)

    Freee API仕様を確認してから登録してください。
    """

    try:
        # ContextVar に receipt_id をセットして call_freee_api が拾えるようにする
        token = current_receipt_id.set(receipt_id if isinstance(receipt_id, int) else None)
        try:
            result = await run_expense_agent(message, session_id=req.job_id)
        finally:
            current_receipt_id.reset(token)

        if result.get("status") == "failed":
            raise HTTPException(status_code=500, detail=result.get("message", "登録に失敗しました"))

        freee_id = result.get("freee_id")
        freee_url = None
        freee_details = None
        if freee_id:
            freee_url = f"https://secure.freee.co.jp/expense_applications_v2/{freee_id}"
            # デモ用: 審査員が Freee アカウント無しで登録内容を確認できるよう詳細を取得
            try:
                freee_details = await get_expense_application(freee_id)
            except Exception:
                freee_details = None

            # 領収書が紐付いていなかったら PUT で attach を試みる
            if isinstance(receipt_id, int) and freee_details:
                pls = freee_details.get("purchase_lines") or []
                already_attached = any(pl.get("receipt_id") for pl in pls)
                if not already_attached:
                    _logger.warning(
                        "receipt_id 未添付を検出。PUT で attach を試みます freee_id=%s receipt=%s",
                        freee_id,
                        receipt_id,
                    )
                    ok = await attach_receipt_to_expense_application(freee_id, receipt_id)
                    if ok:
                        # 詳細を再取得
                        try:
                            freee_details = await get_expense_application(freee_id)
                        except Exception as ex:
                            _logger.warning("PUT 後の詳細再取得失敗: %s", ex)

        return SubmitExpenseResponse(
            success=True,
            freee_expense_id=freee_id,
            freee_url=freee_url,
            freee_details=freee_details,
            message=result.get("message", "経費申請を登録しました"),
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
