resource "google_artifact_registry_repository" "backend" {
  repository_id = "auto-expense-backend"
  location      = var.region
  format        = "DOCKER"
  labels        = local.common_labels

  cleanup_policies {
    id     = "delete-old-images"
    action = "DELETE"
    condition {
      older_than = "2592000s"
    }
  }
  cleanup_policies {
    id     = "keep-minimum-versions"
    action = "KEEP"
    most_recent_versions {
      keep_count = 5
    }
  }
}

resource "google_cloud_run_v2_service" "backend" {
  name                = "auto-expense-api-${var.env}"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  # ハッカソン期間中は組織ポリシー (iam.allowedPolicyMemberDomains) により
  # allUsers / allAuthenticatedUsers を IAM に付与できない。代替として
  # Cloud Run 側の IAM invoker check 自体を無効化し、認証なしで呼び出し可能にする。
  # 審査終了後は false (デフォルト) に戻すこと。
  invoker_iam_disabled = true

  labels = local.common_labels

  template {
    service_account = google_service_account.backend.email

    containers {
      image = "us-docker.pkg.dev/cloudrun/container/hello:latest"

      resources {
        limits = {
          memory = "1Gi"
          cpu    = "1"
        }
      }

      ports {
        container_port = 8080
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = "global"
      }
      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "true"
      }
      env {
        name  = "CONFIG_BUCKET_NAME"
        value = google_storage_bucket.config.name
      }
      env {
        name  = "FREEE_REDIRECT_URI"
        value = "${var.backend_url}/api/auth/freee/callback"
      }
      env {
        name  = "FRONTEND_URL"
        value = var.frontend_url
      }
      env {
        name  = "DEMO_MODE"
        value = var.demo_mode ? "true" : "false"
      }

      env {
        name = "FREEE_CLIENT_ID"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app_secrets["freee-client-id"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "FREEE_CLIENT_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app_secrets["freee-client-secret"].secret_id
            version = "latest"
          }
        }
      }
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

resource "google_cloud_run_v2_service_iam_member" "developer_invoker" {
  name     = google_cloud_run_v2_service.backend.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "user:${var.developer_email}"
}

# Firebase Hosting の App Engine SA に invoker 権限付与
resource "google_cloud_run_v2_service_iam_member" "firebase_hosting_invoker" {
  name     = google_cloud_run_v2_service.backend.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.project_id}@appspot.gserviceaccount.com"
}

# IAPサービスアカウントをプロビジョニングしてからCloud Run invoker権限を付与
resource "google_project_service_identity" "iap" {
  provider = google-beta
  project  = var.project_id
  service  = "iap.googleapis.com"
}

resource "google_cloud_run_v2_service_iam_member" "iap_invoker" {
  name     = google_cloud_run_v2_service.backend.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_project_service_identity.iap.email}"
}

resource "google_project_iam_member" "backend_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_project_iam_member" "backend_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.backend.email}"
}
