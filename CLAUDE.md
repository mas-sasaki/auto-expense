# 自律型経費精算AIエージェント (auto-expense)

## プロジェクト概要

領収書 (画像 / PDF) をアップロードするだけで、AI エージェントが経費科目・日当を
自動判定し、Freee に経費申請を下書き登録するシステム。会社の経費規程は GCS 上の
Markdown を動的注入するため、コード変更なしで他社にも適応可能。

ハッカソン提出 (2026/7/10 締切) 後に実運用を想定。

## 技術スタック

| レイヤー | 技術 |
|---|---|
| フロントエンド | React (TypeScript) + Tailwind CSS |
| バックエンド | Python (FastAPI) + Google Cloud Run |
| AI エージェント | Google ADK + Gemini 3 Flash (Agent Platform / Vertex AI) |
| 外部 API | Freee API (OAuth2) |
| ユーザー認証 | Firebase Authentication (Google ログイン) |
| ジョブ状態管理 | Cloud Firestore (ポーリング方式) |

## ディレクトリ構成

```
auto-expense/
├── frontend/          # React + TypeScript
│   └── src/
│       ├── components/
│       └── pages/
├── backend/           # FastAPI
│   ├── agents/        # Google ADK エージェント定義
│   ├── api/           # エンドポイント
│   └── services/      # Freee API クライアント
├── infra/             # Terraform (Cloud Run, Firestore等)
└── docs/              # API仕様書、設計ドキュメント
```

## 主要 API エンドポイント

| エンドポイント | 説明 |
|---|---|
| `POST /api/analyze-receipt` | 領収書 (画像 / PDF) を Gemini で解析、Firestore staging に保存 |
| `GET /api/status/{job_id}` | ジョブの処理状況をポーリング |
| `POST /api/submit-expense` | Freee ファイルボックス登録 + 経費申請作成を一括実行 |
| `POST /api/admin/register-expense-templates` | 社内定義済みの経費科目を Freee に一括登録 |

## ADK エージェント設計

- Freee APIの仕様書をその都度fetchして解釈 (ハードコード排除)
- 不足情報がある場合のみユーザーに質問 (動的UI生成)
- ジョブIDを返してポーリングで進捗を返す (SSEは使わない)
- 社内規約・換算レートはGCSから読み込む (`read_config_file` ツール)
- `call_freee_api` はホワイトリストで許可された 3 エンドポイントのみ呼出可能

## GCS 設定バケット

社内規約・換算レートはgit管理せず、GCSバケットに直接配置する:

```
gs://${CONFIG_BUCKET_NAME}/
├── company-rules.md     # 社内経費・購買ルール（AIのシステムプロンプトに注入）
└── exchange-rates.json  # 外貨換算レート
```

- バケット名: `auto-expense-config-{project_id}`（Terraformで管理）
- テンプレート: `docs/company-rules-template.md`（gitに含む）
- アップロード: `gcloud storage cp company-rules.md gs://${CONFIG_BUCKET_NAME}/company-rules.md`

## 開発規約

- Python: `uv` でパッケージ管理、型アノテーション必須
- TypeScript: strict モード有効
- コミット前に `pre-commit` フック実行
- 環境変数は `.env.local` (gitignore済み)、サンプルは `.env.example`

## 認証フロー

1. ユーザーが Google ログイン (Firebase Auth)
2. Firebase IDトークンをバックエンドに送信
3. バックエンドがトークン検証後、Freee OAuthフローを開始
4. FreeeのアクセストークンはFirestoreにユーザーIDに紐付けて保存

## 外部API メモ

- **Freee API**: OAuth2、クライアントID/Secretは Secret Manager で管理
- **Agent Platform** (旧 Vertex AI): GCP プロジェクトのサービスアカウント認証で Gemini を呼出
