# GCP AIOps Platform Kit

**Cloud-native GCP Platform Engineering + AIOps reference starter**: **Terraform IaC** (`Cloud Run v2`, `Pub/Sub + DLQ`, `Secret Manager`, least-privilege IAM, `Cloud Monitoring` + `Billing Guardrail`) paired with a containerized **FastAPI SLA Watchdog** worker built test-first (**TDD**).

> **Problem Solved:** Threshold breaches shouldn't fire raw duplicate log spam or require over-privileged `Editor` keys. This reference kit decodes Pub/Sub push telemetry via OIDC-authenticated Cloud Run, deduplicates alert storms inside a configurable cooldown window, routes poison payloads to a Dead-Letter Queue, and emits Cloud Logging–native `ERROR`/`WARNING` structured JSON.

---

## Architecture Diagram

```mermaid
flowchart LR
    T[Telemetry Producer] --> P[Pub/Sub Topic\ntelemetry]
    P -- OIDC Push SA\nroles/run.invoker --> R[Cloud Run v2\nFastAPI SLA Watchdog]
    P -- Max 5 retries failed --> DLQ[Pub/Sub DLQ\ntelemetry-dlq]
    R --> E{SlaEvaluator\nCooldown Dedup}
    E -- Suppressed / OK --> S[No Escalation]
    E -- New Warning/Breach --> D[AlertDispatcher]
    D --> L[Cloud Logging JSON\nseverity=ERROR/WARNING]
    D -- Optional Secret Webhook --> W[Webhook Endpoint]
    L --> M[Log-Based Metric +\nMonitoring Alert Policy]
```

---

## Security & Cost Guardrails Baked In

- **Split Least-Privilege Service Accounts:** `watchdog_runtime` SA receives only `secretmanager.secretAccessor`; `pubsub_invoker` SA receives only `roles/run.invoker` + OIDC token verification.
- **Zero-Cost Scale-to-Zero Defaults:** Cloud Run v2 sets `min_instance_count = 0`, `cpu_idle = true`, and `max_instance_count = 3`, plus an optional `google_billing_budget` alert (`monthly_budget_usd = 10`).
- **Built Test-First (TDD):** 11 seam tests covering SLA thresholds, injectable-clock deduplication, Cloud Logging JSON formatting, webhook delivery, and Pub/Sub base64 envelope decoding (`ruff` + `pytest` + `terraform validate` enforced in CI).

---

## Zero-Setup Quickstart

### 1. Local Worker (`uv` or Docker — No GCP Account Required)
```bash
uv sync --dev --python 3.12
uv run uvicorn aiops_watchdog.api:app --reload --port 8080
```

Test a synthetic SLA breach in another terminal (or via Swagger UI at `http://localhost:8080/docs`):
```bash
curl -s -X POST http://localhost:8080/api/evaluate \
  -H "Content-Type: application/json" \
  -d '{"correlation_id":"evt-demo","service":"cloud-sql-pool","metric":"pool_saturation_pct","value":92.5}'
```

### 2. Run Lint, Tests & IaC Validation
```bash
uv run ruff check src tests
uv run pytest -v
terraform fmt -check -recursive infra/terraform
terraform -chdir=infra/terraform init -backend=false
terraform -chdir=infra/terraform validate
```

### 3. Deploy to Your Own GCP Sandbox (Google Cloud Shell / Terraform)
```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars   # set project_id & Artifact Registry image
terraform init
terraform plan
```

---

## Disclaimer

All service names (`radius-edge-gateway`, `cloud-sql-pool`, `payflow-gateway`, `ledger-sync-worker`), telemetry samples ([`data/sample_telemetry.json`](data/sample_telemetry.json)), and Terraform defaults are **100% synthetic**. Zero employer data, internal URLs, or credentials are included.

MIT License © 2026 Lokman Hakim Muhd
