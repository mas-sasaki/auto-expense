output "config_bucket_name" {
  value       = google_storage_bucket.config.name
  description = "社内規約・換算レート等を格納するGCSバケット名"
}

output "backend_service_account_email" {
  value       = google_service_account.backend.email
  description = "バックエンド Cloud Run のサービスアカウント"
}

output "lb_ip" {
  value       = google_compute_global_address.lb.address
  description = "ロードバランサーのグローバルIP（sslip.ioドメインに使用）"
}
