resource "google_compute_global_address" "lb" {
  name    = "auto-expense-ip-${var.env}"
  project = var.project_id
}

resource "google_compute_managed_ssl_certificate" "lb" {
  name    = "auto-expense-cert-${var.env}-${substr(replace(var.domain, ".", "-"), 0, 20)}"
  project = var.project_id
  managed {
    domains = [var.domain]
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "google_compute_region_network_endpoint_group" "backend_neg" {
  name                  = "auto-expense-neg-${var.env}"
  project               = var.project_id
  network_endpoint_type = "SERVERLESS"
  region                = var.region
  cloud_run {
    service = google_cloud_run_v2_service.backend.name
  }
}

resource "google_compute_backend_service" "lb" {
  name    = "auto-expense-backend-svc-${var.env}"
  project = var.project_id

  backend {
    group = google_compute_region_network_endpoint_group.backend_neg.id
  }

  # ハッカソン期間中は組織ポリシー (iam.allowedPolicyMemberDomains) により
  # allAuthenticatedUsers を IAP に付与できないため IAP 自体を無効化する。
  # 代わりに Cloud Run 側で --no-invoker-iam-check により IAM チェックを無効化
  # (gcloud run services update ... --no-invoker-iam-check)。
  # 審査終了後は iap.enabled = true に戻すこと。
  iap {
    enabled              = false
    oauth2_client_id     = var.iap_oauth2_client_id
    oauth2_client_secret = var.iap_oauth2_client_secret
  }

  log_config {
    enable = false
  }
}

resource "google_compute_url_map" "lb" {
  name            = "auto-expense-urlmap-${var.env}"
  project         = var.project_id
  default_service = google_compute_backend_service.lb.id
}

resource "google_compute_url_map" "redirect" {
  name    = "auto-expense-http-redirect-${var.env}"
  project = var.project_id

  default_url_redirect {
    https_redirect         = true
    redirect_response_code = "MOVED_PERMANENTLY_DEFAULT"
    strip_query            = false
  }
}

resource "google_compute_target_https_proxy" "lb" {
  name             = "auto-expense-https-proxy-${var.env}"
  project          = var.project_id
  url_map          = google_compute_url_map.lb.id
  ssl_certificates = [google_compute_managed_ssl_certificate.lb.id]
}

resource "google_compute_target_http_proxy" "redirect" {
  name    = "auto-expense-http-proxy-${var.env}"
  project = var.project_id
  url_map = google_compute_url_map.redirect.id
}

resource "google_compute_global_forwarding_rule" "lb_https" {
  name       = "auto-expense-https-${var.env}"
  project    = var.project_id
  target     = google_compute_target_https_proxy.lb.id
  port_range = "443"
  ip_address = google_compute_global_address.lb.address
}

resource "google_compute_global_forwarding_rule" "lb_http" {
  name       = "auto-expense-http-${var.env}"
  project    = var.project_id
  target     = google_compute_target_http_proxy.redirect.id
  port_range = "80"
  ip_address = google_compute_global_address.lb.address
}

# IAP 無効化中は IAM binding も不要 (組織ポリシーで allAuthenticatedUsers を
# 拒否されるためエラーになる)。IAP を再有効化する際にこのブロックのコメントを解除する。
# resource "google_iap_web_backend_service_iam_binding" "access" {
#   project             = var.project_id
#   web_backend_service = google_compute_backend_service.lb.name
#   role                = "roles/iap.httpsResourceAccessor"
#   members             = length(var.iap_members) > 0 ? var.iap_members : ["allAuthenticatedUsers"]
# }
