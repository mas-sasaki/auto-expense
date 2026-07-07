locals {
  secret_ids = [
    "freee-client-id",
    "freee-client-secret",
    "yahoo-api-key",
  ]
}

resource "google_secret_manager_secret" "app_secrets" {
  for_each  = toset(local.secret_ids)
  secret_id = each.key
  labels    = local.common_labels

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_iam_member" "backend_secret_accessor" {
  for_each  = toset(local.secret_ids)
  secret_id = google_secret_manager_secret.app_secrets[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.backend.email}"
}
