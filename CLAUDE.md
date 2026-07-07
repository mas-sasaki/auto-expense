# 自律型経費精算AIエージェント (auto-expense)

## プロジェクト概要

領収書画像のアップロードまたは移動区間の入力だけで、AIが自律的にFreee APIの仕様を解釈し、経費の下書き登録を完結させるシステム。

ハッカソン提出 (2026/7/10 締切) 後に実運用を想定。

## 技術スタック

| レイヤー | 技術 |
|---|---|
| フロントエンド | React (TypeScript) + Tailwind CSS |
| バックエンド | Python (FastAPI) + Google Cloud Run |
| AI エージェント | Google ADK + Gemini 3 Flash (Agent Platform) |
| 外部 API | Freee API (OAuth2) / Yahoo! 乗換案内 API |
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
│   └── services/      # Freee API, Yahoo API クライアント
├── infra/             # Terraform (Cloud Run, Firestore等)
└── docs/              # API仕様書、設計ドキュメント
```

## 主要 API エンドポイント

| エンドポイント | 説明 |
|---|---|
| `POST /api/analyze-receipt` | 領収書画像を解析し、不足項目を返す |
| `GET /api/status/{job_id}` | ジョブの処理状況をポーリング |
| `POST /api/submit-expense` | 経費データをFreeeに登録 |
| `POST /api/transportation` | 交通費を経路検索から算出・登録 |

## ADK エージェント設計

- Freee APIの仕様書をその都度fetchして解釈 (ハードコード排除)
- 不足情報がある場合のみユーザーに質問 (動的UI生成)
- ジョブIDを返してポーリングで進捗を返す (SSEは使わない)
- 社内規約・換算レートはGCSから読み込む (`read_config_file` ツール)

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

- **Freee API**: OAuth2、クライアントID/Secretは未取得 (要登録: https://developer.freee.co.jp/)
- **Yahoo! 乗換案内API**: 無料枠1,000req/日、APIキーは環境変数 `YAHOO_API_KEY`
- **Agent Platform** (旧 Vertex AI): GCPプロジェクトのサービスアカウント認証
