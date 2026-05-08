# モノレポ構成ルール

全ファイルに適用される共通ルール。

## ディレクトリ構成

```
auto-expense/
├── frontend/          # React (TypeScript) アプリ
│   ├── src/
│   │   ├── components/   # 再利用可能UIコンポーネント
│   │   ├── pages/        # ルート対応ページコンポーネント
│   │   ├── services/     # バックエンドAPIクライアント
│   │   ├── hooks/        # カスタムフック
│   │   └── types/        # 共有型定義 (バックエンドと合わせる)
│   ├── package.json
│   └── vite.config.ts
├── backend/           # FastAPI アプリ
│   ├── api/
│   │   └── routes/       # エンドポイント定義
│   ├── agents/           # Google ADK エージェント
│   ├── services/         # Freee API, Yahoo API クライアント
│   ├── models/           # Pydantic モデル
│   ├── main.py
│   └── pyproject.toml
├── infra/             # Terraform
│   ├── modules/          # 再利用モジュール
│   ├── environments/
│   │   ├── dev/
│   │   └── prod/
│   └── main.tf
├── docs/
│   ├── api/              # API仕様書
│   └── samples/          # テスト用サンプルファイル
└── .claude/
```

## 命名規則

- **リソース名**: `auto-expense-{resource}-{env}` (例: `auto-expense-api-prod`)
- **環境変数**: SCREAMING_SNAKE_CASE、末尾に環境名不要 (ファイルで管理)
- **ブランチ名**: `feature/`, `fix/`, `chore/` プレフィックス

## フロント↔バック間の型共有

- バックエンドの Pydantic モデルを正とする
- フロントエンドの `src/types/` はバックエンドモデルと手動で同期
- APIレスポンス型は `types/api.ts` に集約

## 環境変数管理

| ファイル | 用途 | git管理 |
|---|---|---|
| `backend/.env.example` | サンプル (必須キーのみ) | ✅ |
| `backend/.env.local` | 実際の値 | ❌ |
| `frontend/.env.example` | サンプル | ✅ |
| `frontend/.env.local` | 実際の値 | ❌ |

## 各サービスの起動ポート

- フロントエンド: `5173` (Vite デフォルト)
- バックエンド: `8000` (FastAPI)
- フロントエンドからバックエンドへのプロキシ: Vite の `proxy` 設定で `/api` → `localhost:8000`
