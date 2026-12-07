# Repository Guidelines (`gcp-aiops-platform-kit`)

## Commands
- Sync Python 3.12 env: `uv sync --dev --python 3.12`
- Lint: `uv run ruff check src tests`
- Run TDD suite: `uv run pytest -v`
- Start local Pub/Sub push worker: `uv run uvicorn aiops_watchdog.api:app --reload --port 8080`
- Validate IaC (Cloud Shell / CI): `terraform fmt -check -recursive infra/terraform` and `terraform -chdir=infra/terraform validate`

## Confirmed Boundary Seams (TDD Rules)
1. **SLA Evaluator (`src/aiops_watchdog/evaluator.py`):** Evaluates `OK | WARNING | BREACH` thresholds and suppresses repeated alerts within `cooldown_seconds`.
2. **Escalation Notifier (`src/aiops_watchdog/notifier.py`):** Emits Cloud Logging–formatted JSON (`StructuredLogSink`) or posts HTTP webhooks (`WebhookSink`) behind `AlertDispatcher`.
3. **Cloud Run HTTP Worker (`src/aiops_watchdog/api.py`):** Decodes GCP Pub/Sub base64 push envelopes (`POST /pubsub/push`) and raw telemetry (`POST /api/evaluate`).

## Hard Constraints
- Keep `data/sample_telemetry.json`, tests, and Terraform defaults **100% synthetic**. Never add employer names, internal IPs, billing IDs, or credentials.
- Enforce scale-to-zero Cloud Run (`min_instance_count = 0`, `cpu_idle = true`) and least-privilege separate runtime/invoker IAM service accounts.
