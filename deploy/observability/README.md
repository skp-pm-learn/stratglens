# Local OpenTelemetry stack (Grafana + Prometheus + OTel Collector)

Visualize **Claude Code's native telemetry (Layer A)** — token usage, cost, sessions,
tool decisions — that StratGlens runs emit when `STRATGLENS_OTEL_ENABLED=true`.

```
Claude Code CLI (host)  --OTLP/gRPC :4317-->  OTel Collector
   --Prometheus :8889-->  Prometheus :9090  --query-->  Grafana :3000
```

## Prerequisites
- **Docker Desktop** (includes `docker compose`). Install on Windows with:
  ```powershell
  winget install Docker.DockerDesktop
  ```
  Then launch Docker Desktop once and wait until it reports "running".

## 1. Bring up the stack
```powershell
docker compose -f deploy/observability/docker-compose.yml up -d
```
- Grafana:    http://localhost:3000  (login disabled; opens straight in)
- Prometheus: http://localhost:9090
- Collector:  OTLP gRPC on `localhost:4317`, metrics on `localhost:8889/metrics`

The **"Claude Code — StratGlens"** dashboard is auto-provisioned in Grafana.

## 2. Point StratGlens at the collector
In `.env`:
```
STRATGLENS_OTEL_ENABLED=true
STRATGLENS_OTEL_METRICS_EXPORTER=otlp
STRATGLENS_OTEL_LOGS_EXPORTER=otlp
STRATGLENS_OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
STRATGLENS_OTEL_EXPORTER_OTLP_PROTOCOL=grpc
```
Restart the API server so the new settings load, then start a comparison run. The
Claude Code CLI the harness spawns exports metrics to the collector.

## 3. Watch
Open Grafana → dashboard **Claude Code — StratGlens**. Metrics appear within a few
seconds of the run making its first model call.

## Troubleshooting
- **Panel shows "No data"** — metric names depend on the collector's Prometheus
  exporter. Check the exact names at http://localhost:8889/metrics (look for
  `claude_code_*`) or in Grafana → Explore, and adjust the panel query. The counters
  typically end in `_total` and embed the unit (e.g. `claude_code_cost_usage_USD_total`,
  `claude_code_token_usage_tokens_total`).
- **Nothing arrives** — confirm `STRATGLENS_OTEL_ENABLED=true` took effect (restart the
  server) and that the collector is up: `docker compose -f deploy/observability/docker-compose.yml logs otel-collector`.
- **Port clash** — Grafana 3000 / Prometheus 9090 / collector 4317 must be free. Edit
  the `ports:` in `docker-compose.yml` if needed.

## Tear down
```powershell
docker compose -f deploy/observability/docker-compose.yml down
```
