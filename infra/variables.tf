variable "project_id" {
  type        = string
  description = "Google Cloud プロジェクトID"
}

variable "project_number" {
  type        = string
  description = "Google Cloud プロジェクト番号（Firebase Hosting SA用）"
}

variable "region" {
  type        = string
  description = "デプロイリージョン"
  default     = "asia-northeast1"
}

variable "env" {
  type        = string
  description = "環境名"
  validation {
    condition     = contains(["dev", "prod"], var.env)
    error_message = "env は dev または prod を指定してください。"
  }
}

variable "backend_url" {
  type        = string
  description = "バックエンドCloud RunのベースURL（FREEE_REDIRECT_URI生成用）"
  default     = ""
}

variable "frontend_url" {
  type        = string
  description = "フロントエンドのベースURL（FRONTEND_URL環境変数用）"
  default     = ""
}

variable "domain" {
  type        = string
  description = "IAP + LB用ドメイン（例: 34.102.147.57.sslip.io）"
  default     = "placeholder.sslip.io"
}

variable "iap_oauth2_client_id" {
  type        = string
  description = "IAP用 OAuth2クライアントID（GCPコンソールで手動作成）"
  default     = ""
}

variable "iap_oauth2_client_secret" {
  type        = string
  description = "IAP用 OAuth2クライアントシークレット"
  sensitive   = true
  default     = ""
}

variable "iap_members" {
  type        = list(string)
  description = "IAPアクセスを許可するメンバー"
  default     = []
}

variable "developer_email" {
  type        = string
  description = "開発者のGoogleアカウント（Cloud Run invoker権限付与用）"
}

variable "demo_mode" {
  type        = bool
  description = "デモモード有効化（Freee APIをモックレスポンスで代替する）"
  default     = false
}

locals {
  common_labels = {
    env        = var.env
    managed_by = "terraform"
    project    = "auto-expense"
  }
}
