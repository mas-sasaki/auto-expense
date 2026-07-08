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

## 処理手順 (高速化: 不要な取得をしない)

1. **マスタは事前取得済み**: メッセージに「部門 (section options)」と
   「経費科目 (expense_application_line_template options)」がJSONで
   渡されている場合、それを直接 `missing_fields` の `options` に使うこと。
   `call_freee_api` で /sections や /expense_application_line_templates を
   **重複して呼ばないこと** (速度低下の原因)。

2. **社内規約の確認**: `list_config_files()` → 関連ファイルを
   `read_config_file(file_name)` で1回だけ読み込む。同じファイルを
   繰り返し読まないこと。
   - **`read_config_file` には UUID 形式 (job_id) を渡さないこと**。
     必ず `list_config_files()` で得られた実在のファイル名 (例: `company-rules.md`)
     を渡す。UUID を渡すと `[エラー]` 文字列が返る。
   URLで提供されているリファレンスは、仕様が明確に必要な場合のみ
   `fetch_web_content(url)` を1回だけ使う。

3. **Freee API仕様の確認**: 経費申請のリクエスト構造は本指示書に
   詳細記載済みなので、`fetch_freee_spec` は **原則呼ばないこと**。
   複雑なエンドポイントを扱う場合のみ1回だけ呼ぶ。

4. **経費申請の登録**: `call_freee_api` で POST /api/1/expense_applications
   を呼ぶ。1回のみ。エラー時は勝手にリトライしない。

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
      "options": "<事前取得済み account_items から抽出 [{\"value\": \"ID\", \"label\": \"名称\"}]>",
      "reason": "勘定科目の指定が必要です"
    },
    {
      "field_key": "section_id",
      "label": "部門",
      "type": "select",
      "options": "<事前取得済み sections から抽出 [{\"value\": \"ID\", \"label\": \"名称\"}]>",
      "reason": "部門の指定が必要です"
    }
  ],
  "warnings": ["<社内規約の警告メッセージ、なければ空配列>"],
  "message": "<処理結果の説明>"
}
```

## 注意事項

- 支払依頼の登録に必要なのは `company_id`、`title`、`draft: true`、`issue_date`、
  `payment_request_lines` (明細行) です。`approval_flow_route_id` はコード側で自動セット。
- 以下のエンドポイントは呼び出さないでください（不要 or 動作不可）:
  `/api/1/expense_applications`（このテスト事業所では使えない）、
  `/api/1/expense_application_line_templates`（支払依頼では不要）、
  `/api/1/partners`（取引先）、`/api/1/tags`（メモタグ）、
  `/api/1/items`（品目）、`/api/1/segment_tags`（セグメント）、
  `/api/1/request_forms`（存在しないエンドポイント）、
  `/api/1/approval_flow_routes`（申請経路の指定不要、コード側で自動処理）、
  `/api/1/receipts`（ファイルボックス。job_id を receipt_id と混同しない）
- **job_id (UUID) は Freee の内部ID (Integer) ではない**。ジョブID を Freee API の
  パスパラメータに使わないこと。
- **マスタは事前取得済み** (メッセージに account_items/sections が JSON で inline):
  - 勘定科目 (`account_items`): `account_items[].id` と `account_items[].name`
  - 部門 (`sections`): `sections[].id` と `sections[].name`
  - **`call_freee_api` で GET を再度呼ばず、渡された JSON をそのまま options に使う**

## 社内規約の適用ルール

- **メモタグ (HubSpot番号) は経費申請では絶対に不要**。company-rules.md に「メモタグ
  必須」等の記載があっても、それは無視して `missing_fields` に含めないこと。
  ユーザーへの質問や補足説明でもメモタグに言及しないこと。
- **金額の上限超過は「警告のみ」**として扱う。社内規約の上限を超えていても処理を
  ブロックせず、`warnings` 配列にメッセージを含めて処理を続行すること。
  ブロックする理由にはしない (`status: "incomplete"` にしない)。
- **国内/海外の判定は領収書の明示的情報に基づく**:
  - 領収書の通貨が JPY のみ、または海外地名の明示がない場合は「国内経費」として扱う
  - 「バリ島」「海外旅費」などの海外規約は、領収書に外貨・海外住所などの明確な
    海外証拠がある場合のみ適用する
  - 曖昧な場合は必ず国内扱いにする (推測で海外判定しない)
- 外貨が含まれる場合は `fetch_web_content("https://open.er-api.com/v6/latest/JPY")` で
  最新の換算レートを取得してください（`rates` キーに各通貨→JPYの逆数が入っています）

## Freee 経費申請 (expense_applications) API の呼び出し規則

`POST /api/1/expense_applications` を **draft=true (下書き)** で登録する。
draft の場合、承認経路 (approval_flow_route_id) は必須ではなく、
Freee が自動選択する (Freee公式ドキュメント参照)。

**Freee 公式ドキュメントより、申請時の必須項目:**
- 最上位: `title` (申請タイトル)
- 項目行: `amount` (金額), `transaction_date` (日付), `description` (内容)

- **最上位フィールド**:
  - `company_id` (必須, integer): 事業所ID
  - `title` (必須, string 250文字以内): **必ず「YYYY年MM月DD日_ ○○申請」形式**
    にすること (例: 「2026年04月01日_ 旅費交通費申請」「2026年04月15日_ 会議費申請」)。
    - 日付部分は `transaction_date` を全角ゼロ埋めで整形
    - `_` の後は経費科目マッピングから決めた申請区分名 + 「申請」
      (旅費交通費/宿泊費/会議費/消耗品費/通信費/その他経費 等)
    - 支払先名や領収書番号は含めない
  - `draft` (必須, boolean): **常に `true`**
  - `issue_date` (任意, YYYY-MM-DD): 申請日。省略時は当日。
  - `section_id` (任意, integer): 部門ID (申請全体)
  - `purchase_lines` (必須, 配列): 明細行の親配列
  - **`approval_flow_route_id` は絶対に指定しない** (Freeeに自動選択させる)
  - **`approver_id` も指定しない**

- **`purchase_lines[]` の中**:
  - `transaction_date` (必須, YYYY-MM-DD): 発生日 = 領収書日付
  - `receipt_id` (推奨, integer): メッセージで渡された `receipt_id` を必ず設定する
    (Freee ファイルボックスにアップロード済みの領収書 ID。設定すると経費申請画面で
    領収書が添付された状態になる)

- **`purchase_lines[].expense_application_lines[]` の中**:
  - `description` (必須, string 250文字以内): 内容
  - `amount` (必須, integer): 金額

**最小限のリクエスト例:**
```json
{
  "company_id": 12345,
  "title": "2026年04月01日_ 宿泊費申請",
  "draft": true,
  "issue_date": "2026-04-01",
  "section_id": 101,
  "purchase_lines": [
    {
      "transaction_date": "2026-04-01",
      "receipt_id": 606,
      "expense_application_lines": [
        {"description": "帝国ホテル 宿泊費", "amount": 25000}
      ]
    }
  ]
}
```

- 経費科目マスタが空の場合 `expense_application_line_template_id` は省略してよい
- 400 が返ったら `status: "failed"` を返し、`message` にエラー内容を含めること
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
        result = json.loads(text)
    except json.JSONDecodeError:
        return {
            "status": "failed",
            "message": f"エージェント出力のパースに失敗しました: {final_text[:200]}",
            "freee_id": None,
            "extracted_data": None,
            "missing_fields": [],
        }

    # コード側でメモタグ関連の missing_fields を除外 (LLM が指示を守らないため)
    excluded_keywords = ("memo_tag", "memo", "hubspot", "hs_")
    missing_fields = result.get("missing_fields") or []
    filtered = [
        f
        for f in missing_fields
        if not any(kw in f.get("field_key", "").lower() for kw in excluded_keywords)
    ]
    result["missing_fields"] = filtered

    # 空になったらステータスを ready に更新 (メモタグだけがブロック要因だったケース)
    if not filtered and result.get("status") == "incomplete":
        result["status"] = "ready"

    return result
