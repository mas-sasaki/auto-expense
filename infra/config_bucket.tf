resource "google_storage_bucket" "config" {
  name                        = "auto-expense-config-${var.project_id}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true

  labels = local.common_labels

  versioning {
    enabled = true
  }
}

resource "google_storage_bucket_iam_member" "backend_config_reader" {
  bucket = google_storage_bucket.config.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_service_account" "backend" {
  account_id   = "auto-expense-backend-${var.env}"
  display_name = "auto-expense backend service account (${var.env})"
}
