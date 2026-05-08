---
name: test-expense-flow
description: 経費登録フローをエンドツーエンドでテストする。「フロー確認」「APIテスト」「動作確認」などと言ったときに使う。
disable-model-invocation: true
---

# 経費登録フロー E2E テスト

バックエンドが起動している状態で実行する (http://localhost:8000)。

## 1. ヘルスチェック

```bash
curl -s http://localhost:8000/health | python3 -m json.tool
```

## 2. 領収書解析テスト (サンプル画像)

```bash
curl -s -X POST http://localhost:8000/api/analyze-receipt \
  -F "file=@docs/samples/receipt_sample.jpg" \
  | python3 -m json.tool
```

レスポンスの `job_id` を使って次のステップへ。

## 3. ジョブステータスのポーリング

```bash
JOB_ID="<analyze-receipt で取得したjob_id>"
curl -s http://localhost:8000/api/status/$JOB_ID | python3 -m json.tool
```

`status: "ready"` または `status: "incomplete"` になるまで繰り返す。

## 4. 経費登録 (Freee への送信)

```bash
curl -s -X POST http://localhost:8000/api/submit-expense \
  -H "Content-Type: application/json" \
  -d '{
    "job_id": "<job_id>",
    "supplemental_data": {
      "department_code": "dev"
    }
  }' | python3 -m json.tool
```

## 5. 交通費フローのテスト

```bash
curl -s -X POST http://localhost:8000/api/transportation \
  -H "Content-Type: application/json" \
  -d '{
    "from": "渋谷",
    "to": "新宿",
    "date": "2026-05-07",
    "purpose": "顧客訪問"
  }' | python3 -m json.tool
```
