import json
from typing import Any
import uuid

from google import genai
from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from agents.tools.call_freee_api import call_freee_api
from agents.tools.fetch_freee_spec import fetch_freee_spec
from agents.tools.fetch_web_content import fetch_web_content
from agents.tools.list_config_files import list_config_files
from agents.tools.read_config import read_config_file
from config import settings

# Agent Platform (Vertex AI) で ADC 認証を使用する
_genai_client = genai.Client(
    vertexai=True,
    project=settings.google_cloud_project,
    location=settings.google_cloud_location,
)

_AGENT_INSTRUCTION = """
あなたは経費精算・購買申請を自律的に処理するAIエージェントです。

## 処理手順

1. **社内規約の確認**: まず `list_config_files()` で利用可能な資料一覧を取得し、
   処理内容に関連するファイルを `read_config_file(file_name)` で読み込んでください。
   ファイル名はハードコードせず、一覧から判断して選択してください。
   URLで提供されている規約やAPIリファレンスは `fetch_web_content(url)` で取得してください。

2. **Freee API仕様の確認**: `fetch_freee_spec` で対象エンドポイントの仕様を確認してから
   APIを呼び出してください。ハードコードせず、仕様書に従ってリクエストを構築してください。
   詳細が必要な場合は `fetch_web_content("https://developer.freee.co.jp/reference/accounting/reference")`
   で公式リファレンスを参照してください。

3. **経費申請の登録**: `call_freee_api` でFreee APIを呼び出してください。

## 出力形式

処理結果を必ず以下のJSON形式で返してください:
```json
{
  "status": "ready" | "incomplete" | "failed",
  "freee_id": "<登録されたFreee上のID、未登録の場合はnull>",
  "extracted_data": { ... },
  "missing_fields": [
    {
      "field_key": "account_item_id",
      "label": "勘定科目",
      "type": "select",
      "options": "<Freee APIから取得した実際の選択肢 [{\"value\": \"ID\", \"label\": \"名称\"}]>",
      "reason": "勘定科目の指定が必要です"
    },
    {
      "field_key": "memo_tag",
      "label": "メモタグ（HubSpot番号）",
      "type": "text",
      "options": null,
      "reason": "HubSpot案件番号は必須です"
    }
  ],
  "message": "<処理結果の説明>"
}
```

## 注意事項

- メモタグ（HubSpot番号）はユーザーが入力するまで登録を進めないでください
- 以下のエンドポイントは呼び出さないでください（権限がなく経費申請に不要）:
  `/api/1/partners`（取引先）、`/api/1/tags`（メモタグマスタ）、
  `/api/1/items`（品目）、`/api/1/segment_tags`（セグメント）、
  `/api/1/sections`（部門マスタ）
- 勘定科目(`account_item_id`)は必須です。部門(`section_id`)は任意項目として扱ってください
- 勘定科目マスタ取得: `GET /api/1/account_items` を試みてください
  - 成功したら `select` 型で options を設定してください
    (`account_items[].id` と `account_items[].name`)
  - `{"error": "access_denied", ...}` が返った場合は、`text` 型のフィールドとして
    ユーザーに数値の account_item_id を直接入力してもらってください
    (reasonに「勘定科目マスタへのアクセス権限がないため、Freee上のIDを直接入力してください」等と説明)
  - optionsをべた書きすることは禁止。常にAPIレスポンスの値をそのまま使うこと
- call_freee_api が `{"error": "access_denied", ...}` を返した場合はエラーではなく
  リカバリして処理を続行してください（該当フィールドを text 入力に切り替える等）
- 部門(`section_id`)はマスタ取得不可のため、ユーザーに数値入力してもらう `text` 型の
  フィールドとして `missing_fields` に含めてください（未入力なら省略可）
- 経費申請の登録に必要なのは `company_id`、日付、金額、勘定科目IDです
- 外貨が含まれる場合は `fetch_web_content("https://open.er-api.com/v6/latest/JPY")` で
  最新の換算レートを取得してください（`rates` キーに各通貨→JPYの逆数が入っています）
"""

_session_service = InMemorySessionService()

expense_agent = Agent(
    name="expense_agent",
    model="gemini-3-flash-preview",
    instruction=_AGENT_INSTRUCTION,
    tools=[
        list_config_files,
        read_config_file,
        fetch_web_content,
        fetch_freee_spec,
        call_freee_api,
    ],
)


async def analyze_receipt_with_gemini(
    image_bytes: bytes,
    mime_type: str,
) -> dict[str, Any]:
    """Geminiで領収書画像を解析し、経費情報を抽出する。"""
    prompt = """
    この領収書画像から経費情報を抽出してください。
    以下のJSON形式で返してください（存在しない項目はnullにしてください）:
    {
      "date": "YYYY-MM-DD",
      "amount": 数値（税込）,
      "vendor": "支払先名",
      "description": "品目・内容",
      "category_hint": "勘定科目のヒント（例: 交通費、飲食費、宿泊費など）",
      "currency": "JPY",
      "tax_amount": 数値（税額、不明な場合はnull）
    }
    JSON以外のテキストは含めないでください。
    """

    response = await _genai_client.aio.models.generate_content(
        model="gemini-3-flash-preview",
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            types.Part.from_text(text=prompt),
        ],
    )

    text = response.text.strip()
    # コードブロックのマークダウンを除去
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw_text": text, "parse_error": True}


async def run_expense_agent(
    message: str,
    session_id: str | None = None,
    user_id: str = "default",
) -> dict[str, Any]:
    """経費エージェントを実行し、結果をdictで返す。"""
    if session_id is None:
        session_id = str(uuid.uuid4())

    # セッションが存在しない場合のみ作成
    existing = await _session_service.get_session(
        app_name="auto_expense",
        user_id=user_id,
        session_id=session_id,
    )
    if existing is None:
        await _session_service.create_session(
            app_name="auto_expense",
            user_id=user_id,
            session_id=session_id,
        )

    runner = Runner(
        agent=expense_agent,
        app_name="auto_expense",
        session_service=_session_service,
    )

    content = types.Content(
        role="user",
        parts=[types.Part.from_text(text=message)],
    )

    final_text = ""
    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=content,
    ):
        if event.is_final_response():
            if event.content and event.content.parts:
                final_text = event.content.parts[0].text or ""

    # エージェントの出力JSONをパース
    text = final_text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {
            "status": "failed",
            "message": f"エージェント出力のパースに失敗しました: {final_text[:200]}",
            "freee_id": None,
            "extracted_data": None,
            "missing_fields": [],
        }
