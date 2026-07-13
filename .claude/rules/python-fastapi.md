---
paths:
  - "backend/**/*.py"
---

# Python (FastAPI) 規約

## 基本方針

- Python 3.12+, 全関数に型アノテーション必須
- パッケージ管理は `uv` を使用 (`pip` 直接実行禁止)
- 非同期処理: ルートハンドラーは `async def` で定義
- `uv run pytest` でテスト実行

## エラーハンドリング

| 場所 | ルール |
|---|---|
| 内部処理 | `raise ... from e` で例外を連鎖させて呼び出し元に伝播させる |
| `main()` のみ | `sys.exit(1)` で終了する (他の関数では使わない) |

```python
# 内部処理: 例外を連鎖して伝播
async def save_job(job_id: str, data: dict) -> None:
    try:
        await db.collection("jobs").document(job_id).set(data)
    except Exception as e:
        raise RuntimeError(f"ジョブ保存に失敗しました: {job_id}") from e
```

## リンター・フォーマッター (ruff)

設定ファイル: `backend/ruff.toml`, `backend/pyproject.toml`

### コード変更後は必ず以下を実行する

```bash
# フォーマット
uv run ruff format backend/

# リント + 自動修正
uv run ruff check backend/ --fix
```

コミット前に両コマンドが **エラーゼロ** であることを確認する。

### 主要ルール (ruff.toml より)

| カテゴリ | ルール | 内容 |
|---|---|---|
| `ANN` | 型アノテーション | 全関数の引数・戻り値に型必須 (`self`/`cls` 除く) |
| `I` | isort | インポート順序を自動整列 |
| `B` | bugbear | バグになりやすいパターンを禁止 |
| `S` | bandit | セキュリティ上問題のある記述を禁止 |
| `N` | pep8-naming | クラスはPascalCase, 関数・変数はsnake_case |
| `UP` | pyupgrade | Python 3.12+ の新しい記法に自動アップグレード |

### 型アノテーション例

```python
# NG
def get_expense(job_id, include_draft=False):
    ...

# OK
async def get_expense(job_id: str, include_draft: bool = False) -> ExpenseResponse:
    ...
```

### インポート順序 (isort)

```python
# 1. 標準ライブラリ
from typing import Any, Literal

# 2. サードパーティ
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

# 3. プロジェクト内 (known-first-party: api, agents, services, models)
from models.expense import AnalyzeReceiptResponse
from services.freee_client import FreeeClient
```

## ディレクトリ構成

```
backend/
├── api/
│   └── routes/
│       ├── receipt.py      # POST /api/analyze-receipt, /api/submit-expense
│       ├── status.py       # GET /api/status/{job_id}
│       ├── auth.py         # Freee OAuth 認証フロー
│       └── admin.py        # 経費科目マスタ一括登録
├── agents/
│   ├── expense_agent.py    # ADK エージェント定義
│   ├── firestore_session_service.py  # Firestore バックエンド Session
│   └── tools/              # ADK ツール定義
├── services/
│   ├── freee_client.py     # Freee API クライアント
│   └── job_service.py      # Firestore ジョブ管理
├── models/
│   ├── expense.py          # 経費関連 Pydantic モデル
│   └── job.py              # ジョブステータスモデル
├── main.py
├── pyproject.toml
└── ruff.toml
```

## Pydantic モデル

リクエスト/レスポンスは必ず Pydantic モデルで定義する:

```python
from pydantic import BaseModel

class MissingField(BaseModel):
    field_key: str
    label: str
    type: Literal["text", "select", "date"]
    options: list[str] | None = None
    reason: str

class AnalyzeReceiptResponse(BaseModel):
    job_id: str
    status: Literal["processing", "incomplete", "ready", "failed"]
    extracted_data: dict[str, Any] | None = None
    missing_required_fields: list[MissingField] = []
```

## FastAPI ルート定義

```python
from fastapi import APIRouter, UploadFile

router = APIRouter(prefix="/api", tags=["expense"])

@router.post("/analyze-receipt", response_model=AnalyzeReceiptResponse)
async def analyze_receipt(file: UploadFile) -> AnalyzeReceiptResponse:
    ...
```

- レスポンスモデルは `response_model=` で必ず指定
- HTTPエラーは `raise HTTPException(status_code=..., detail=...)` を使用

## Gemini API (Agent Platform)

**`google-cloud-aiplatform` は非推奨。`google-genai` を使う:**

```python
# NG: 非推奨
from google.cloud import aiplatform

# OK: 新しい Gen AI SDK
from google import genai

client = genai.Client()  # ADC で自動認証 (環境変数: GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION)
response = client.models.generate_content(
    model="gemini-3-flash-preview",
    contents="...",
)
```

| モデル | 用途 |
|---|---|
| `gemini-3.1-pro-preview` | 複雑な推論・コーディング・リサーチ |
| `gemini-3-flash-preview` | 高速・バランス型 (エージェントのデフォルト) |
| `gemini-3.1-flash-lite-preview` | 軽量・高頻度タスク |

## 環境変数

`pydantic-settings` で管理する:

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    google_cloud_project: str
    freee_client_id: str
    freee_client_secret: str

    model_config = SettingsConfig(env_file=".env.local")

settings = Settings()
```

## Google ADK エージェント

```python
from google.adk.agents import Agent
from google.adk.tools import FunctionTool

expense_agent = Agent(
    model="gemini-3-flash-preview",  # Agent Platform (旧 Vertex AI) のモデル
    tools=[fetch_freee_spec_tool, call_freee_api_tool],
    instruction="Freee APIの仕様書を読み込み、経費登録に必要なリクエストを構築してください...",
)
```

- `fetch_freee_spec_tool`: Freee OpenAPI specをfetchするツール
- `call_freee_api_tool`: Freee APIを呼び出すツール
- ツール定義は `agents/tools/` に配置

## Firestore (ジョブ状態管理)

```python
from google.cloud import firestore

db = firestore.AsyncClient()

async def save_job_status(job_id: str, status: dict) -> None:
    await db.collection("jobs").document(job_id).set(status)
```

## テスト

設定ファイル: `backend/pyproject.toml` (`asyncio_mode = "auto"`, `testpaths = ["tests"]`)

```
backend/tests/
├── unit/          # 外部依存をモック化したユニットテスト
├── integration/   # アプリ内部の結合テスト (HTTPXでFastAPIをテスト)
├── functional/    # 実際の外部サービスに接続するテスト (任意・CI除外)
├── conftest.py    # 共通フィクスチャ
└── __init__.py
```

### テスト実行

```bash
uv run pytest                          # 全テスト
uv run pytest tests/unit/              # ユニットテストのみ
uv run pytest -m "not functional"      # 外部接続テストを除外
uv run pytest --cov=. --cov-report=html  # カバレッジレポート
```

### モックパターン

```python
# 外部API (Firestore, Vertex AI等) は unittest.mock でモック化する
from unittest.mock import AsyncMock, patch

async def test_save_job(mocker):
    mock_db = mocker.AsyncMock()
    mocker.patch("services.job_service.db", mock_db)
    # ...
```

```python
# functional テストは pytest.mark.functional でCI除外
import pytest

@pytest.mark.functional
async def test_freee_api_integration():
    # 実際のFreee APIに接続するテスト
    ...
```

## 禁止事項

- グローバル変数での状態管理 (Firestore を使う)
- `except Exception: pass` (必ず具体的な例外処理)
- ハードコードされた Freee API のフィールド名やエンドポイント (ADK に判断させる)
- `ruff` エラーが残った状態でのコミット
- 型アノテーションの省略 (`Any` の多用も避ける)
