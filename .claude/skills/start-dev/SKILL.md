---
name: start-dev
description: フロントエンドとバックエンドの開発サーバーを起動する。「開発サーバー起動」「サーバー立ち上げ」「start dev」などと言ったときに使う。
disable-model-invocation: true
---

# 開発サーバー起動

フロントエンドとバックエンドをそれぞれ起動する。

## バックエンド起動

```bash
cd backend
uv run uvicorn main:app --reload --port 8000
```

## フロントエンド起動

別ターミナルで:

```bash
cd frontend
npm run dev
```

起動後のアクセス先:
- フロントエンド: http://localhost:5173
- バックエンド API: http://localhost:8000
- API ドキュメント (Swagger): http://localhost:8000/docs

## 環境変数の確認

起動前に `.env.local` が存在することを確認:

```bash
ls backend/.env.local || echo "WARNING: .env.local が見つかりません。.env.example をコピーして設定してください。"
```
