output "cloud_run_url" {
  description = "HTTPS endpoint URL of the provisioned AIOps SLA Watchdog service."
  value       = google_cloud_run_v2_service.watchdog.uri
}

output "pubsub_topic_id" {
  description = "Primary Pub/Sub topic receiving raw telemetry events."
  value       = google_pubsub_topic.telemetry.id
}

output "dlq_topic_id" {
  description = "Dead-letter Pub/Sub topic capturing unprocessable telemetry events."
  value       = google_pubsub_topic.telemetry_dlq.id
}

output "service_account_email" {
  description = "Least-privilege Cloud Run runtime service account email."
  value       = google_service_account.watchdog_runtime.email
}
