---
paths:
  - "infra/**/*.tf"
  - "infra/**/*.tfvars"
---

# Terraform 規約 (GCP / Cloud Run)

## 基本方針

- Terraform 1.9+
- GCSバックエンドでstateを管理
- `terraform fmt` 適用済みのコードのみコミット
- `terraform plan` を確認してから `apply`

## ディレクトリ構成

```
infra/
├── modules/
│   ├── cloud-run/          # Cloud Run サービス共通モジュール
│   ├── firestore/          # Firestore 設定
│   └── firebase-auth/      # Firebase Authentication
├── environments/
│   ├── dev/
│   │   ├── main.tf
│   │   ├── variables.tf
│   │   ├── outputs.tf
│   │   └── terraform.tfvars
│   └── prod/
│       ├── main.tf
│       ├── variables.tf
│       ├── outputs.tf
│       └── terraform.tfvars
└── backend.tf              # GCS バックエンド設定
```

## ファイル分割ルール

| ファイル | 内容 |
|---|---|
| `main.tf` | リソース定義 |
| `variables.tf` | 変数定義 (description・type必須) |
| `outputs.tf` | 出力値定義 |
| `versions.tf` | `terraform` ブロック (required_version, required_providers) |
| `terraform.tfvars` | 変数値 (機密情報は含めない) |

### versions.tf

```hcl
terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}
```

### variables.tf — バリデーション

```hcl
variable "env" {
  description = "環境名 (dev / prod)"
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.env)
    error_message = "env は 'dev' または 'prod' を指定してください。"
  }
}
```

## リソース命名規則

`{project}-{resource_type}-{env}` 形式:

```hcl
resource "google_cloud_run_v2_service" "api" {
  name     = "auto-expense-api-${var.env}"
  location = var.region
}
```

## リソースラベル

すべてのリソースに以下のラベルを付与する:

```hcl
locals {
  common_labels = {
    env        = var.env
    managed_by = "terraform"
    project    = "auto-expense"
  }
}
```

## GCS バックエンド

```hcl
terraform {
  backend "gcs" {
    bucket = "auto-expense-tfstate"
    prefix = "terraform/state"
  }
}
```

## Cloud Run モジュール

```hcl
module "backend_api" {
  source = "../../modules/cloud-run"

  name            = "auto-expense-api"
  env             = var.env
  image           = var.backend_image
  region          = var.region
  service_account = google_service_account.backend.email

  env_vars = {
    GOOGLE_CLOUD_PROJECT = var.project_id
    ENVIRONMENT          = var.env
  }

  # シークレットは Secret Manager から注入
  secrets = {
    FREEE_CLIENT_ID     = "freee-client-id"
    FREEE_CLIENT_SECRET = "freee-client-secret"
    YAHOO_API_KEY       = "yahoo-api-key"
  }
}
```

## Secret Manager

機密情報は terraform.tfvars に書かず Secret Manager で管理:

```hcl
resource "google_secret_manager_secret" "freee_client_id" {
  secret_id = "freee-client-id"
  replication {
    auto {}
  }
}
```

## Cloud Run — イメージ管理

### lifecycle.ignore_changes

Terraform はインフラ構成を管理し、コンテナイメージは Cloud Build (CI/CD) が更新する。
`lifecycle.ignore_changes` を設定しないと `terraform apply` のたびに初期イメージに戻る:

```hcl
resource "google_cloud_run_v2_service" "api" {
  name     = "auto-expense-api-${var.env}"
  location = var.region

  template {
    containers {
      image = "us-docker.pkg.dev/cloudrun/container/hello:latest"  # 初期イメージ
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      template[0].labels,
      template[0].revision,
    ]
  }
}
```

### イメージタグ運用

| タグ形式 | 用途 |
|---|---|
| `git-{SHORT_SHA}` (例: `git-abc1234`) | CI/CD での自動デプロイ |
| `v1.2.3` (セマンティックバージョン) | リリース管理 |
| `:latest` | **本番禁止** — どのバージョンか不明でリプロデュースできない |

## IAM 最小権限の原則

Cloud Run サービスアカウントには必要最小限の権限のみ付与:

```hcl
# Vertex AI 利用権限
resource "google_project_iam_member" "backend_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

# Firestore 利用権限
resource "google_project_iam_member" "backend_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.backend.email}"
}
```

## 静的解析

コード変更後に実行する:

```bash
# フォーマット
terraform fmt -recursive

# 構成検証
terraform validate

# Lint (tflint-ruleset-google を有効化)
tflint --recursive

# セキュリティスキャン
trivy config .
```

CI では `fmt -check`, `validate`, `tflint`, `plan` の順で実行する。

## 禁止事項

- `terraform.tfvars` への機密情報の直接記載
- `depends_on` の多用 (implicit dependency を活用する)
- ハードコードされたリージョン (変数化する)
- `destroy` の実行前の確認省略
- Google Cloud Console からの手動リソース変更 (ClickOps 禁止)
- `-auto-approve` フラグの対話的実行での使用 (CI/CDパイプライン内を除く)
- `roles/owner` / `roles/editor` などの基本ロールの使用
- `terraform import` コマンドの直接実行 (import ブロックを使う)
