---
paths:
  - "backend/**/*.py"
  - "infra/**/*.tf"
  - "infra/**/*.tfvars"
---

# Google Cloud 利用ガイドライン

## 認証方式

Google Cloud API の認証は **Application Default Credentials (ADC)** を使用する。
認証コードをコードに書かない:

```bash
# ローカル開発
gcloud auth application-default login

# Cloud Run: メタデータサーバーからサービスアカウント認証情報が自動提供される
```

参考: [ADC の仕組み](https://cloud.google.com/docs/authentication/application-default-credentials)

## サービス名の注意

**Vertex AI は "Agent Platform" に改名された** (正式名称: Gemini Enterprise Agent Platform)。
ドキュメントや古いコード上では "Vertex AI" の表記が残っている場合があるが、同一サービスを指す。

## 公式 SDK の使用

Google Cloud API を呼び出す場合は **Google 公式の Python クライアントライブラリ**を使用する。
AIがコードを生成する際、公式SDKを使わずにREST APIを直接叩くコードを生成する傾向があるため注意:

```python
# OK: Gemini / Agent Platform → google-genai (新SDK)
from google import genai
client = genai.Client()

# OK: Firestore → google-cloud-firestore
from google.cloud import firestore
db = firestore.AsyncClient()

# NG: google-cloud-aiplatform は非推奨 (Gemini API 用途)
from google.cloud import aiplatform  # 使わない

# NG: REST API を直接叩かない
import httpx
res = await httpx.get("https://firestore.googleapis.com/v1/...")
```

## Cloud Run — インフラとデプロイの分離

| 責務 | 管理主体 | 内容 |
|---|---|---|
| サービス定義 | Terraform | Cloud Run サービスの作成・環境変数・スケーリング設定・IAM |
| 初期イメージ | Terraform | サービス作成時のプレースホルダーイメージ |
| イメージのビルド・プッシュ | Cloud Build | アプリケーションコードのビルド・Artifact Registryへのプッシュ |
| イメージの更新 (デプロイ) | Cloud Build | 新リビジョンのデプロイ (`gcloud run deploy`) |

Terraform の `lifecycle.ignore_changes` でイメージを除外しないと、
`terraform apply` のたびに初期イメージに上書きされる。詳細は `terraform.md` 参照。

## コンテナイメージタグ

| タグ形式 | 用途 |
|---|---|
| `git-{SHORT_SHA}` | CI/CD での自動デプロイ (再現性あり) |
| `v1.2.3` | リリース管理 |
| `:latest` | **本番禁止** — どのバージョンか不明でリプロデュースできない |

## IAM 最小権限

- `roles/owner` / `roles/editor` などの基本ロールは使用しない
- Cloud Run サービスアカウントには必要最小限の権限のみ付与する

```hcl
# Vertex AI 利用権限
resource "google_project_iam_member" "backend_vertex" {
  role   = "roles/aiplatform.user"
  member = "serviceAccount:${google_service_account.backend.email}"
}

# Firestore 利用権限
resource "google_project_iam_member" "backend_firestore" {
  role   = "roles/datastore.user"
  member = "serviceAccount:${google_service_account.backend.email}"
}
```

## 環境分離

ローカルとクラウド環境の差を吸収するため、環境ごとに以下のパラメータを調整する:

| パラメータ | dev | prod |
|---|---|---|
| Cloud Run `min_instances` | 0 (コスト最適化) | 1以上 |
| Cloud Run `max_instances` | 少数 | 十分なスケール数 |
| アラート通知先 | 開発チーム | 運用チーム |

## Artifact Registry クリーンアップ

古いイメージが蓄積しないようにクリーンアップポリシーを設定する:

```hcl
resource "google_artifact_registry_repository" "backend" {
  repository_id = "auto-expense-backend"
  location      = var.region
  format        = "DOCKER"

  cleanup_policies {
    id     = "delete-old-images"
    action = "DELETE"
    condition {
      older_than = "2592000s"  # 30日
    }
  }

  cleanup_policies {
    id     = "keep-minimum-versions"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }
}
```
