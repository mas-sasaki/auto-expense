---
name: check-freee-spec
description: Freee API の最新仕様を確認・整理する。「Freee仕様確認」「APIスペック更新」などと言ったときに使う。
disable-model-invocation: true
---

# Freee API 仕様確認

ADK エージェントが参照するFreee APIの仕様を確認・整理する。

## 現在の仕様書ファイルを確認

```bash
ls -la docs/freee-api-spec/ 2>/dev/null || echo "仕様書ディレクトリが未作成です"
```

## Freee API の主要エンドポイント (経費精算関連)

確認すべき主要API:
- `POST /api/1/deals` - 取引 (経費) の登録
- `GET /api/1/expense_applications` - 経費申請一覧
- `POST /api/1/expense_applications` - 経費申請の作成
- `GET /api/1/sections` - 部門一覧 (動的に取得が必要)
- `GET /api/1/items` - 品目一覧 (動的に取得が必要)

## ADK エージェントへの仕様渡し方針

1. エージェント起動時に Freee API のOpenAPI specをfetchする
2. 必須項目と選択項目をエージェントに判断させる
3. `sections` (部門) や `items` (品目) はユーザーのFreeeアカウントから動的取得

## OAuth トークン確認 (開発環境)

```bash
cat backend/.env.local | grep FREEE || echo "Freee OAuthトークンが未設定です"
```

Freeeデベロッパー登録先: https://developer.freee.co.jp/
