locals {
  labels = {
    managed_by = "terraform"
    workload   = "aiops-sla-watchdog"
  }
}

# 1. Least-Privilege Identities (Separate Runtime vs. Pub/Sub Push Invoker)
resource "google_service_account" "watchdog_runtime" {
  account_id   = "${var.service_name}-sa"
  display_name = "AIOps SLA Watchdog Runtime SA"
}

resource "google_service_account" "pubsub_invoker" {
  account_id   = "${var.service_name}-push"
  display_name = "Pub/Sub Push Invoker SA"
}

# 2. Telemetry Pub/Sub Topic + Dead-Letter Queue (DLQ)
resource "google_pubsub_topic" "telemetry_dlq" {
  name   = "${var.service_name}-telemetry-dlq"
  labels = local.labels
}

resource "google_pubsub_topic" "telemetry" {
  name   = "${var.service_name}-telemetry"
  labels = local.labels
}

# 3. Scoped Secret Manager Placeholder for Outgoing Alert Webhook
resource "google_secret_manager_secret" "alert_webhook" {
  secret_id = "${var.service_name}-alert-webhook"
  labels    = local.labels

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_iam_member" "watchdog_secret_access" {
  secret_id = google_secret_manager_secret.alert_webhook.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.watchdog_runtime.email}"
}

# 4. Serverless Cloud Run v2 Worker (Scale-to-Zero Free-Tier Friendly)
resource "google_cloud_run_v2_service" "watchdog" {
  name                = var.service_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  labels              = local.labels

  template {
    service_account = google_service_account.watchdog_runtime.email

    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }

    containers {
      image = var.container_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle = true
      }

      env {
        name  = "COOLDOWN_SECONDS"
        value = "300"
      }

      startup_probe {
        http_get {
          path = "/health"
        }
      }
    }
  }
}

# Only the dedicated Pub/Sub push identity can invoke Cloud Run
resource "google_cloud_run_v2_service_iam_member" "pubsub_push_invoker" {
  project  = google_cloud_run_v2_service.watchdog.project
  location = google_cloud_run_v2_service.watchdog.location
  name     = google_cloud_run_v2_service.watchdog.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.pubsub_invoker.email}"
}

# 5. Authenticated Pub/Sub Push Subscription with Retry + DLQ
resource "google_pubsub_subscription" "telemetry_push" {
  name   = "${var.service_name}-push-sub"
  topic  = google_pubsub_topic.telemetry.id
  labels = local.labels

  ack_deadline_seconds = 20

  push_config {
    push_endpoint = "${google_cloud_run_v2_service.watchdog.uri}/pubsub/push"

    oidc_token {
      service_account_email = google_service_account.pubsub_invoker.email
      audience              = google_cloud_run_v2_service.watchdog.uri
    }
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "300s"
  }

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.telemetry_dlq.id
    max_delivery_attempts = 5
  }

  depends_on = [google_cloud_run_v2_service_iam_member.pubsub_push_invoker]
}

# 6. Log-Based SLA Breach Metric + Cloud Monitoring Alert Policy
resource "google_logging_metric" "sla_breach_events" {
  name        = "${var.service_name}-breach-count"
  description = "Counts structured BREACH escalations emitted by AIOps Watchdog."
  filter      = "resource.type=\"cloud_run_revision\" AND jsonPayload.event_type=\"aiops_sla_escalation\" AND jsonPayload.sla_status=\"BREACH\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }
}

resource "google_monitoring_alert_policy" "sla_breach_alert" {
  display_name = "${var.service_name} — Active SLA Breach Spike"
  combiner     = "OR"

  conditions {
    display_name = "SLA breach events > 0 within 60s"

    condition_threshold {
      filter          = "resource.type=\"cloud_run_revision\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.sla_breach_events.name}\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "60s"

      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }
}

# 7. Optional Free-Tier Cost Guardrail Budget
resource "google_billing_budget" "free_tier_guardrail" {
  count = var.enable_budget_alert ? 1 : 0

  billing_account = var.billing_account_id
  display_name    = "${var.service_name} Monthly Budget Guardrail"

  budget_filter {
    projects = ["projects/${var.project_id}"]
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.monthly_budget_usd)
    }
  }

  threshold_rules {
    threshold_percent = 0.8
  }
}
