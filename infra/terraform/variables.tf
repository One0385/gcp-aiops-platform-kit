variable "project_id" {
  description = "GCP Project ID where AIOps resources are provisioned."
  type        = string
}

variable "region" {
  description = "Primary GCP region (default: Singapore / asia-southeast1)."
  type        = string
  default     = "asia-southeast1"
}

variable "service_name" {
  description = "Cloud Run service name for the AIOps SLA Watchdog worker."
  type        = string
  default     = "gcp-aiops-watchdog"
}

variable "container_image" {
  description = "Container image URI stored in Artifact Registry."
  type        = string
}

variable "enable_budget_alert" {
  description = "Set true to provision a free-tier billing guardrail budget alert."
  type        = bool
  default     = false
}

variable "billing_account_id" {
  description = "GCP Billing Account ID (required only when enable_budget_alert is true)."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Monthly budget cap in USD for free-tier guardrail notifications."
  type        = number
  default     = 10
}
