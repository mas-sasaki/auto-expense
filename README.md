# auto-expense — 自律型経費精算AIエージェント

領収書 (画像 / PDF) をアップロードするだけで、AI エージェントが経費科目・日当を自動判定し、Freee に経費申請を下書き登録します。会社の経費規程は GCS 上の Markdown を動的注入するため、コード変更なしで他社にも適応可能です。

## 特徴

- **AI によるリクエスト動的生成** — Freee API 仕様書と社内規約をランタイムで読み込み、ハードコードなしでリクエストを構築
- **動的フォーム生成** — 不足情報がある場合のみ、必要な項目を UI に動的表示
- **複数領収書の一括処理** — 画像 / PDF を並列 OCR し、1 つの経費申請にまとめて登録
- **旅費規程の自動適用** — 出張系領収書を検出したら日当を自動計算 (日別内訳付き)

## 技術スタック

| レイヤー | 技術 |
|---|---|
| フロントエンド | React (TypeScript) + Tailwind CSS |
| バックエンド | Python (FastAPI) + Google Cloud Run |
| AI エージェント | Google ADK + Gemini 3 Flash (Agent Platform / Vertex AI) |
| 外部 API | Freee API (OAuth2) |
| ユーザー認証 | Firebase Authentication (Google ログイン) |
| ジョブ状態管理 | Cloud Firestore |

## セットアップ

### 前提条件

- [Nix](https://nixos.org/) + [direnv](https://direnv.net/) (開発環境管理)
- Google Cloud プロジェクト (Agent Platform, Cloud Run, Firestore 有効化済み)
- Freee デベロッパーアカウント ([developer.freee.co.jp](https://developer.freee.co.jp/))

### 開発環境の起動

```bash
# リポジトリをクローン
git clone <repo-url>
cd auto-expense

# direnv で Nix 環境を自動読み込み (初回は数分かかります)
direnv allow

# 環境変数を設定
cp backend/.env.example backend/.env.local
# .env.local を編集して各APIキーを設定

# 開発サーバー起動 (Claude Code から /start-dev でも可)
cd backend && uv run uvicorn main:app --reload &
cd frontend && npm run dev
```

### 環境変数

`backend/.env.local` に以下を設定:

```
# Google Cloud
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_APPLICATION_CREDENTIALS=path/to/service-account.json

# Freee OAuth
FREEE_CLIENT_ID=your-client-id
FREEE_CLIENT_SECRET=your-client-secret

# Firebase
FIREBASE_PROJECT_ID=your-project-id
```

## API ドキュメント

バックエンド起動後、`http://localhost:8000/docs` で Swagger UI を確認できます。

### 主要エンドポイント

| メソッド | パス | 説明 |
|---|---|---|
| `POST` | `/api/analyze-receipt` | 領収書 (画像 / PDF) を解析してジョブIDを返す |
| `GET` | `/api/status/{job_id}` | ジョブの処理状況を取得 |
| `POST` | `/api/submit-expense` | 証憑登録 → 経費申請の作成をまとめて実行 |
| `POST` | `/api/admin/register-expense-templates` | 社内定義済みの経費科目を Freee に一括登録 |

## Claude Code スキル

このプロジェクトには以下のカスタムスキルが含まれています:

| スキル | 説明 |
|---|---|
| `/start-dev` | 開発サーバーを起動 |
| `/test-expense-flow` | 経費登録フローをE2Eテスト |
| `/check-freee-spec` | Freee API仕様の確認手順を表示 |

## ライセンス

MIT
