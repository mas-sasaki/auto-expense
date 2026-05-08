# auto-expense — 自律型経費精算AIエージェント

領収書の画像をアップロードするか、移動区間を入力するだけで、AIが自律的にFreee APIの仕様を解釈して経費の下書き登録を完結させます。

## 特徴

- **AIによるAPIリクエスト動的生成** — Freee APIの仕様書をその都度読み込み、ハードコードなしでリクエストを構築
- **動的フォーム生成** — 不足情報がある場合のみ、必要な項目をUIに動的表示
- **交通費の自動計算** — 出発地と到着地を入力するだけで、Yahoo! 乗換案内APIから運賃を自動取得

## 技術スタック

| レイヤー | 技術 |
|---|---|
| フロントエンド | React (TypeScript) + Tailwind CSS |
| バックエンド | Python (FastAPI) + Google Cloud Run |
| AI エージェント | Google ADK + Gemini 3 Flash (Agent Platform) |
| 外部 API | Freee API (OAuth2) / Yahoo! 乗換案内 API |
| ユーザー認証 | Firebase Authentication (Google ログイン) |
| ジョブ状態管理 | Cloud Firestore |

## セットアップ

### 前提条件

- [Nix](https://nixos.org/) + [direnv](https://direnv.net/) (開発環境管理)
- Google Cloud プロジェクト (Agent Platform, Cloud Run, Firestore 有効化済み)
- Freee デベロッパーアカウント ([developer.freee.co.jp](https://developer.freee.co.jp/))
- Yahoo! デベロッパーアカウント (乗換案内API)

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

# Yahoo! 乗換案内 API
YAHOO_API_KEY=your-api-key

# Firebase
FIREBASE_PROJECT_ID=your-project-id
```

## API ドキュメント

バックエンド起動後、`http://localhost:8000/docs` で Swagger UI を確認できます。

### 主要エンドポイント

| メソッド | パス | 説明 |
|---|---|---|
| `POST` | `/api/analyze-receipt` | 領収書画像を解析してジョブIDを返す |
| `GET` | `/api/status/{job_id}` | ジョブの処理状況を取得 |
| `POST` | `/api/submit-expense` | 経費データをFreeeに登録 |
| `POST` | `/api/transportation` | 交通費を経路検索から算出・登録 |

## Claude Code スキル

このプロジェクトには以下のカスタムスキルが含まれています:

| スキル | 説明 |
|---|---|
| `/start-dev` | 開発サーバーを起動 |
| `/test-expense-flow` | 経費登録フローをE2Eテスト |
| `/check-freee-spec` | Freee API仕様の確認手順を表示 |

## ライセンス

MIT
