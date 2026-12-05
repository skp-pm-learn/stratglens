# StratGlens — Full Documentation

A multi-agent **competitive-intelligence** web app built on the **Claude Agent SDK**.
Give it your own company's capability profile plus 2–3 competitors, and it researches
those competitors from the public web and produces a structured, cited comparison:
capability **overlaps**, **whitespace/gaps**, each competitor's **market position**,
and recent **news/signals** that may affect their roadmap.

It is equally a working **showcase** of modern agentic engineering — an agentic
harness, Skills, memory management, guardrails, observability/traces, and evaluation
pipelines — each made first-class and surfaced through the API and a thin dashboard.

> This document is the deep reference. For a quick start see [README.md](../README.md);
> for the design summary see [ARCHITECTURE.md](ARCHITECTURE.md); for a click-through
> walkthrough see [DEMO.md](DEMO.md).

---

## Table of contents

1. [What StratGlens does](#1-what-stratglens-does)
2. [Architecture at a glance](#2-architecture-at-a-glance)
3. [The six showcase pillars](#3-the-six-showcase-pillars)
4. [Request → run lifecycle](#4-request--run-lifecycle)
5. [Component reference](#5-component-reference)
6. [Data model](#6-data-model)
7. [API reference](#7-api-reference)
8. [Build phases (how it was assembled and why)](#8-build-phases-how-it-was-assembled-and-why)
9. [Configuration](#9-configuration)
10. [Running, testing, and evaluating](#10-running-testing-and-evaluating)
11. [How to use each component (recipes)](#11-how-to-use-each-component-recipes)
12. [Design choices & FAQ](#12-design-choices--faq)

---

## 1. What StratGlens does

A product strategist at "NorthStar Analytics" wants to know how they stack up against
Databricks and Snowflake. They:

1. Paste their own **capability document** (free text describing what their product does).
2. Name **1–3 competitors**.

StratGlens then:

- Parses the baseline doc into a **structured capability taxonomy** (categories,
  capabilities, maturity) and stores it in memory.
- **Researches each competitor** from the public web (WebSearch / WebFetch).
- **Analyses recent news** that may bend competitors' roadmaps.
- **Maps** competitor capabilities onto the baseline taxonomy to derive:
  - **Overlaps** — where everyone competes,
  - **Whitespace** — gaps nobody (or only you) covers,
  - **Market position** — a crisp statement of where each competitor stands.
- Writes a **cited markdown report** plus structured `Finding` / `NewsSignal` rows.

Every LLM call, tool call, and subagent hop emits a **trace span** and passes through
**guardrail hooks**; the dashboard streams the live timeline over SSE and renders the
final report, traces, memory, and eval dashboards.

---

## 2. Architecture at a glance

```
Browser (/ui)  ──REST + SSE──►  FastAPI (app/)
   │  POST /companies   (baseline + capability doc → profile + memory seed)
   │  POST /runs        (baseline + competitors → background run)
   ▼
comparison_service.run_comparison
   ├─ GuardrailEngine   (SDK hooks: UserPromptSubmit / PreToolUse / PostToolUse / Stop)
   ├─ RunTracer         (SQLite spans + guardrail rows, live SSE, Langfuse)
   └─ harness.run_agent → claude_agent_sdk.query(options)
        ├─ orchestrator  (system prompt + Task + web tools + memory tools + Skills)
        ├─ subagents:    baseline-profiler, competitor-researcher, news-analyst,
        │                comparison-analyst, report-synthesizer
        └─ memory MCP server (memory_write / memory_search) ↔ SQLite + Chroma
   ▼
parse_report → Report + Findings + NewsSignals + Sources (SQLite)
   ▼
GET /runs/{id}/report · /findings · /traces · /guardrails · /events (SSE)
```

**Layered view:**

```
┌─────────────────────────────────────────────────────────────────────┐
│  web/index.html — thin single-file dashboard (5 views, vanilla JS)    │
├─────────────────────────────────────────────────────────────────────┤
│  app/routers/* — FastAPI routers (companies, runs, traces, memory,    │
│                  guardrails, evals)                                   │
├───────────────┬───────────────┬───────────────┬──────────────────────┤
│  agents/      │  guardrails/  │ observability/│  evals/                │
│  harness      │  checks +     │ event bus +   │  metrics + judges +    │
│  subagents    │  hook engine  │ SQLite sink + │  runner + datasets     │
│  prompts      │               │ Langfuse      │                        │
│  tools        │               │               │                        │
├───────────────┴───────────────┴───────────────┴──────────────────────┤
│  comparison.py / comparison_service.py — report parsing + orchestration│
├─────────────────────────────────────────────────────────────────────┤
│  memory/store.py — SQLite rows + Chroma vectors (semantic recall)      │
├─────────────────────────────────────────────────────────────────────┤
│  db.py / models.py / schemas.py / config.py — persistence + settings   │
└─────────────────────────────────────────────────────────────────────┘
```

**Key property — offline-first.** The API, dashboard, eval pipeline, and the entire
test suite run with **no API key and no network**. Only a *live agent run* needs
`ANTHROPIC_API_KEY` + Node.js + the Claude Code CLI. This is achieved with a
deterministic embedder, a reference-report eval dataset, and mocked-SDK tests.

---

## 3. The six showcase pillars

| Pillar | Where it lives | Why it is there |
|---|---|---|
| **Agentic harness** | `app/agents/harness.py` (`build_options`, `run_agent`) | Wraps `claude_agent_sdk.query()` with all options (subagents, Skills, hooks, tools, caps) and normalizes the SDK message stream into `HarnessEvent`s. The one place the agent loop is configured and consumed. |
| **Subagents** | `app/agents/subagents.py` (5 `AgentDefinition`s) | Specialization. One orchestrator fans work out to focused workers (profiler, researcher, news, comparison, synthesizer), each with its own system prompt and tool set. Cheaper models do the legwork; the capable model orchestrates and writes. |
| **Skills** | `.claude/skills/*/SKILL.md` | Reusable analysis *procedures* the agents can invoke (capability extraction, competitor research, whitespace, positioning, synthesis). Loaded via `setting_sources=["project"]`, `skills="all"`. Keeps methodology out of brittle prompt strings. |
| **Memory management** | `app/memory/store.py` + `app/agents/tools.py` | SQLite rows + Chroma vectors behind two in-process MCP tools (`memory_write` / `memory_search`). Demonstrates write/retrieve, semantic recall, dedup/consolidation — profiles and dossiers persist across runs. |
| **Guardrails** | `app/guardrails/` (`checks.py` + `engine.py`) | Safety + quality enforced as SDK hooks: prompt-injection/PII scanning, WebFetch domain policy, cost/iteration caps (deny), report schema + citation gates. Every decision is recorded and streamed. |
| **Observability / traces** | `app/observability/` (`events.py`, `tracing.py`) | Two sinks: a SQLite span timeline for a self-contained in-app view (streamed live over SSE), and Langfuse for token/cost/latency dashboards. |
| **Evaluation pipeline** | `app/evals/` (`metrics.py`, `judges.py`, `runner.py`, `datasets/`) | Golden-set harness with deterministic metrics + LLM-as-judge, persisted `EvalRun`/`EvalResult`, and regression deltas vs the previous run. Runs offline against reference reports. |

---

## 4. Request → run lifecycle

1. **`POST /companies`** — the strategist submits name + capability doc. The server
   creates a `Company` (role `baseline`), and seeds the capability text into **memory**
   (a `MemoryItem` + Chroma vector). (A live run can later invoke the
   `baseline-profiler` subagent / `capability-extraction` Skill to parse it into a
   structured `CapabilityProfile`.)
2. **`POST /runs`** — names 1–3 competitors against a baseline company. Returns **202**
   with a `run_id` and launches the comparison as a background `asyncio` task
   (`launch_comparison`). A `Run` row is created with status `pending`/`running`.
3. **`comparison_service.run_comparison`** wires three collaborators around the harness:
   - a **`GuardrailEngine`** whose `build_hooks()` is attached to the SDK options,
   - a **`RunTracer`** subscribed to both harness events and guardrail events,
   - the **harness** itself (`build_options` + `run_agent`).
4. The **orchestrator** (Opus) plans and dispatches subagents via the `Task` tool:
   - `competitor-researcher` (one per competitor) uses WebSearch/WebFetch,
   - `news-analyst` gathers recent signals,
   - `comparison-analyst` maps capabilities and derives overlaps/whitespace/position,
   - `report-synthesizer` writes the final cited markdown.
   Memory tools (`memory_write`/`memory_search`) persist and recall dossiers throughout.
5. **Guardrail hooks fire** at each boundary: `UserPromptSubmit` (injection/PII scan),
   `PreToolUse` (domain policy + caps → *deny*), `PostToolUse` (warn on untrusted
   fetched content), `Stop` (validate report sections + citation count).
6. **`RunTracer`** records every harness/guardrail event as a `Span`/`GuardrailEvent`
   row, publishes it to the **SSE event bus**, and mirrors it to **Langfuse** if enabled.
7. On completion, **`parse_report`** splits the markdown into `Finding`, `NewsSignal`,
   and `Source` rows; the tracer **finalizes** the `Run` (status, cost, latency rollup).
8. The UI reads **`/runs/{id}/report`**, **`/findings`**, **`/traces`**, **`/guardrails`**,
   and watches **`/runs/{id}/events`** live.

---

## 5. Component reference

### 5.1 Configuration — `app/config.py`
Pydantic-settings `Settings`, env prefix `STRATGLENS_`, `.env` supported. Holds the
Anthropic key, model IDs (`orchestrator_model=claude-opus-5-5`,
`worker_model`/`judge_model=claude-sonnet-5-5`), Langfuse keys/host (disabled by
default), the SQLite URL (async + sync) under `data/`, the Chroma `vector_dir`, and the
safety caps (`max_tool_calls_per_run=60`, `max_fetches_per_run=40`, `max_usd_per_run=5.0`,
`fetch_allowed_domains`/`fetch_blocked_domains`). Secrets default to empty so the app
imports and runs offline; a feature fails loudly only when actually exercised. Exports
`ROOT_DIR`, `DATA_DIR`, and a module-level `settings` singleton.

### 5.2 App factory — `app/main.py`
`create_app()` builds the FastAPI app with a lifespan that creates `data/`+`vector/` and
calls `init_db()`. Registers `/` (name/status/ui/docs links) and `/health`, then
`_register_routers` imports the six routers (each guarded by `ModuleNotFoundError` so a
partial checkout still boots). Mounts the dashboard as static files at `/ui`.
`app = create_app()`.

### 5.3 Persistence — `app/db.py`, `app/models.py`, `app/schemas.py`
- **`db.py`** — `create_async_engine` + `async_session_maker`, `init_db()` (creates
  tables), and a `get_session()` FastAPI dependency. Uses `aiosqlite` + `greenlet` for
  async SQLite.
- **`models.py`** — all SQLModel tables (see [§6](#6-data-model)); JSON columns via
  `sa_column=Column(JSON)`; enums for roles/status/span-type/finding-type/memory-kind.
- **`schemas.py`** — request DTOs: `CompanyCreate`, `RunCreate` (validator enforces
  1–3 non-empty competitors).

### 5.4 Memory — `app/memory/store.py`
- **`HashingEmbedder`** — deterministic, md5-bucketed, L2-normalized embeddings. No
  model download, no network → the semantic layer works offline and tests are
  reproducible. (Swap for a real embedder in production.)
- **`MemoryStore`** — Chroma-backed; `write` (with dedup), `search` (returns
  `MemoryHit`s), `consolidate`, `count`. `default_memory_store()` returns a persistent
  client rooted at `vector_dir`.

### 5.5 Agent harness — `app/agents/`
- **`harness.py`** — the heart.
  - `build_options(*, store, system_prompt, model, worker_model, synthesis_model,
    hooks, guardrails, can_use_tool, permission_mode="bypassPermissions", max_turns,
    max_budget_usd, cwd=ROOT_DIR, extra_allowed_tools)` →
    a `ClaudeAgentOptions` with `allowed_tools` (Task, WebSearch, WebFetch, memory
    tools), `setting_sources=["project"]`, `skills="all"`, the five subagents, and the
    guardrail hooks (auto-attached from `guardrails.build_hooks()` when `hooks` is None).
  - `compose_comparison_prompt(baseline_name, competitors, baseline_profile_text)` —
    builds the orchestrator's task prompt.
  - `run_agent(prompt, options, *, query_fn=None, on_event=None)` — consumes the SDK
    message stream, translating each message/block into a `HarnessEvent` and preferring
    `ResultMessage.result` for the final text. `query_fn` is injectable → tests pass a
    mocked stream; production passes `claude_agent_sdk.query`.
  - Dataclasses `HarnessEvent`, `HarnessResult`.
- **`subagents.py`** — `build_subagents(worker_model, synthesis_model)` returns the five
  `AgentDefinition`s. `WEB_SEARCH="WebSearch"`, `WEB_FETCH="WebFetch"`.
- **`prompts.py`** — `ORCHESTRATOR_SYSTEM` + the five subagent prompts, each embedding
  an `_UNTRUSTED` block (treat web/doc content as data, flag injection) and a
  `_GROUNDING` block (cite source URLs, never fabricate).
- **`tools.py`** — `build_memory_tools(store)` returns two `@tool`-decorated async
  handlers with full JSON schemas; `build_memory_server(store)` wraps them in
  `create_sdk_mcp_server("memory","1.0.0",...)`. Tools are addressed as
  `mcp__memory__memory_write` / `mcp__memory__memory_search`.

### 5.6 Guardrails — `app/guardrails/`
- **`checks.py`** — pure, side-effect-free functions (all unit-tested):
  `scan_prompt_injection`, `scan_pii`, `extract_urls`,
  `check_domain_allowed(url, allowed, blocked)` (subdomain match; blocked wins),
  `missing_sections`, `count_citations`, `has_min_citations`, `DEFAULT_REQUIRED_SECTIONS`.
- **`engine.py`** — `GuardrailEngine` with async hook methods
  (`user_prompt_submit` / `pre_tool_use` / `post_tool_use` / `stop`),
  `GuardrailConfig.from_settings()`, and `build_hooks()` → a dict of `HookMatcher`
  lists the SDK understands. Records each decision into `.events` (and an optional
  `on_event` sink); `.violations` exposes the blocking ones. `PreToolUse` denies via
  the SDK contract (`permissionDecision:"deny"` + reason); `Stop` blocks a report that
  misses required sections or minimum citations.

### 5.7 Observability — `app/observability/`
- **`events.py`** — an in-memory `EventBus` (subscribe/unsubscribe/publish/close) and
  `sse_format(q, run_id, event_bus)` async generator yielding `open`/`message`/`done`
  SSE frames. A module-level `bus` singleton connects the run task to the SSE endpoint.
- **`tracing.py`** — `LangfuseTracer` (best-effort; silently disabled without keys) and
  `RunTracer(run_id, session_maker, event_bus, langfuse)` with `handle_harness_event`,
  `handle_guardrail_event`, `start`, and `finalize(result, error)` (rolls up `Run`
  status/cost/latency). `_map_event` maps event kinds → `SpanType`.
  `make_langfuse_tracer()` builds a tracer from settings.

**Two observability layers.** The above is *Layer B* — StratGlens instruments the SDK
message stream + hooks into its own spans. *Layer A* is **Claude Code's native
OpenTelemetry**: the Agent SDK drives the Claude Code CLI, which emits OTel metrics
(`claude_code.token.usage`, `claude_code.cost.usage`, session/tool counters) and event
logs when telemetry env vars are set. The harness passes these through to the CLI
subprocess when `STRATGLENS_OTEL_ENABLED=true` (the SDK merges `options.env` over the
parent environment). Point it at any OTel backend:

```powershell
# local debugging — print metrics to the console
STRATGLENS_OTEL_ENABLED=true
STRATGLENS_OTEL_METRICS_EXPORTER=console
STRATGLENS_OTEL_LOGS_EXPORTER=console

# production — export to an OTLP collector (Grafana / Honeycomb / Datadog / Langfuse OTel)
STRATGLENS_OTEL_ENABLED=true
STRATGLENS_OTEL_METRICS_EXPORTER=otlp
STRATGLENS_OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
STRATGLENS_OTEL_EXPORTER_OTLP_PROTOCOL=grpc
```

Use **Layer A** for low-effort fleet-level cost/token/usage metrics; use **Layer B**
(the SQLite sink + Langfuse) for semantic, per-run trace trees with guardrail
annotations. Wiring lives in `app/agents/harness.py` (`build_options`, env block).

### 5.8 Comparison domain — `app/comparison.py`, `app/comparison_service.py`
- **`comparison.py`** — `parse_report(markdown)` → `ParsedReport(findings, news,
  sources)`. Splits markdown headings, classifies sections
  (overlap/whitespace/position/news), extracts bullets/paragraphs and URLs.
- **`comparison_service.py`** — `run_comparison(run_id, baseline_name, competitors, *,
  store, session_maker, event_bus, baseline_doc, query_fn, langfuse)` orchestrates the
  whole run (engine + tracer + harness), persists `Report`/`Finding`/`NewsSignal`/
  `Source`, and finalizes. `launch_comparison(...)` fires it as an `asyncio` task.

### 5.9 Evaluation — `app/evals/`
- **`metrics.py`** — deterministic `MetricResult` producers: `citation_coverage`,
  `schema_validity`, `competitor_coverage`, `keyword_recall`, plus `DETERMINISTIC_METRICS`.
- **`judges.py`** — LLM-as-judge scaffolding; `default_judges()` is empty without a key
  (so offline eval runs on deterministic metrics only).
- **`runner.py`** — `load_dataset`, `run_eval` (persists `EvalRun`/`EvalResult` and a
  regression delta vs the previous run).
- **`__main__.py`** — CLI (`python -m app.evals <dataset>`).
- **`datasets/competitive_golden.json`** — two reference cases with gold reports.

### 5.10 Routers — `app/routers/`
companies, runs, traces, memory, guardrails, evals — see [§7](#7-api-reference).

### 5.11 Dashboard — `web/index.html`
A single-file, no-build dashboard (vanilla JS) with five views: New comparison, Run
(live SSE timeline via `EventSource`), Traces, Evals, Memory. Served at `/ui`.

### 5.12 Skills — `.claude/skills/*/SKILL.md`
`capability-extraction`, `competitor-research`, `whitespace-analysis`,
`market-positioning`, `report-synthesis`. Each is a markdown procedure the agents load
and follow; they keep methodology versioned and out of prompt strings.

---

## 6. Data model

All SQLModel tables in `app/models.py`:

| Table | Purpose |
|---|---|
| **Company** | A baseline or competitor (`role`: baseline/competitor), name, domain. |
| **CapabilityProfile** / **Capability** | Structured taxonomy parsed from a baseline doc: category, name, description, maturity. |
| **Source** | Fetched research docs/URLs (url, title, fetched_at, content hash) — citation provenance. |
| **Run** | A comparison job: baseline, competitors, status, timestamps, cost/latency rollup. |
| **Span** | Trace-sink rows: run_id, parent, `SpanType` (llm/tool/subagent/hook), name, in/out summary, tokens, cost, latency, status. |
| **Finding** | `FindingType` (overlap/whitespace/position), competitor, statement, evidence, confidence. |
| **NewsSignal** | competitor, headline, url, date, roadmap_impact. |
| **Report** | The final markdown report for a run. |
| **MemoryItem** | Relational side of the vector store: kind, key, text, embedding id, timestamps. |
| **GuardrailEvent** | A recorded guardrail decision (hook, check, action, reason). |
| **EvalRun** / **EvalResult** | An eval run and its per-metric scores (score, pass/fail, details, regression delta). |

Enums: `CompanyRole`, `RunStatus`, `SpanType`, `FindingType`, `MemoryKind`.

---

## 7. API reference

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Service info (name, status, ui + docs links). |
| GET | `/health` | Liveness. |
| POST | `/companies` | Create baseline + seed capability doc into memory. |
| GET | `/companies` · `/companies/{id}/profile` | List companies / read a profile. |
| POST | `/runs` | Start a comparison (1–3 competitors) in the background → **202** + run_id. |
| GET | `/runs` · `/runs/{id}` | List / get run status + rollups. |
| GET | `/runs/{id}/report` | Final markdown report. |
| GET | `/runs/{id}/findings` | Structured findings + news signals. |
| GET | `/runs/{id}/traces` | Persisted span timeline + guardrail events. |
| GET | `/runs/{id}/guardrails` | Guardrail events for a run. |
| GET | `/runs/{id}/events` | **SSE** live agent timeline. |
| GET | `/memory/search?q=` · `/memory/stats` | Semantic memory search / stats. |
| POST | `/evals/run` | Run an eval dataset (metrics + judges). |
| GET | `/evals` · `/evals/{id}` | List / get eval runs + results. |

Interactive docs at `/docs` (OpenAPI) when the server is running.

---

## 8. Build phases (how it was assembled and why)

The project grew from a bare FastAPI scaffold through nine phases; **each phase ended
green (tests pass) and was committed**. Understanding the phases is the fastest way to
understand the dependency order of the components.

| Phase | Theme | What landed | Why this order |
|---|---|---|---|
| **0** | Foundation & config | Extended `requirements.txt`; `config.py` (keys, models, db, caps); app factory + router skeleton; documented Node/CLI prerequisite. | Everything downstream reads `settings`; the factory is the mount point. |
| **1** | Persistence & memory | `db.py`, `models.py`, `memory/store.py` (SQLite + Chroma: write/search/consolidate). | Agents and tracing need tables and a memory layer to write into. |
| **2** | Harness, subagents, Skills, tools | `agents/{harness,subagents,tools,prompts}.py`; `.claude/skills/*`; in-process memory MCP tools; WebSearch/WebFetch wired. Mocked-SDK unit test + flagged live smoke. | The core agent loop; built only after memory exists for its tools to target. |
| **3** | Guardrails | `guardrails/{checks,engine}.py` — injection/PII/domain/caps/report checks as SDK hooks; events persisted. | Hooks attach to the harness options, so the harness had to exist first. |
| **4** | Observability & streaming | `observability/{events,tracing}.py` — SQLite span sink + Langfuse + SSE event bus. | Consumes harness + guardrail events, so both had to emit events first. |
| **5** | Comparison domain & report | `comparison.py` (report parsing), `comparison_service.py` (orchestration), companies/runs API. | Ties harness + guardrails + tracing into one runnable job and persists findings. |
| **6** | Eval pipeline | `evals/*` — metrics, judges, golden set, runner, CLI, `POST /evals/run`. | Evaluates the report shape the comparison phase produces. |
| **7** | Thin dashboard | `web/index.html` (5 views) + memory/guardrails routers. | Additive UI over a complete API. |
| **8** | Docs & demo | README, `docs/ARCHITECTURE.md`, `docs/DEMO.md`, `samples/`, `scripts/seed_demo.py`, this file. | Captures how to run and extend it. |

> **Why phases at all?** Each pillar depends on the previous one's event contract
> (memory → harness → hooks → tracing → orchestration → evals). Building in this order
> kept the test suite green at every commit and meant each layer could be unit-tested in
> isolation against mocks before the next layer leaned on it.

---

## 9. Configuration

All settings use the `STRATGLENS_` env prefix (or an `.env` file). The common ones:

| Env var | Default | Meaning |
|---|---|---|
| `STRATGLENS_ANTHROPIC_API_KEY` | `""` | Required only for **live agent runs** and LLM judges. |
| `STRATGLENS_ORCHESTRATOR_MODEL` | `claude-opus-5-5` | Orchestrator + synthesis model. |
| `STRATGLENS_WORKER_MODEL` | `claude-sonnet-5-5` | Research subagents. |
| `STRATGLENS_JUDGE_MODEL` | `claude-sonnet-5-5` | LLM-as-judge. |
| `STRATGLENS_LANGFUSE_ENABLED` | `false` | Turn on Langfuse tracing (Layer B). |
| `STRATGLENS_LANGFUSE_PUBLIC_KEY` / `_SECRET_KEY` / `_HOST` | `""` / `""` / cloud | Langfuse credentials. |
| `STRATGLENS_OTEL_ENABLED` | `false` | Turn on Claude Code native OTel (Layer A). |
| `STRATGLENS_OTEL_METRICS_EXPORTER` / `_LOGS_EXPORTER` | `otlp` | `console` (local) / `otlp` / `prometheus`. |
| `STRATGLENS_OTEL_EXPORTER_OTLP_ENDPOINT` / `_PROTOCOL` | `localhost:4317` / `grpc` | OTLP collector target. |
| `STRATGLENS_DATABASE_URL` | sqlite under `data/` | Async SQLite DSN. |
| `STRATGLENS_VECTOR_DIR` | `data/chroma` | Chroma persistence dir. |
| `STRATGLENS_MAX_TOOL_CALLS_PER_RUN` | `60` | PreToolUse hard cap (deny). |
| `STRATGLENS_MAX_FETCHES_PER_RUN` | `40` | WebFetch cap (deny). |
| `STRATGLENS_MAX_USD_PER_RUN` | `5.0` | Budget cap. |
| `STRATGLENS_FETCH_ALLOWED_DOMAINS` | `[]` | Allow-list ( `[]` = all public hosts ). |
| `STRATGLENS_FETCH_BLOCKED_DOMAINS` | `[]` | Block-list (blocked always wins). |

**Prerequisites for live runs:** Python 3.11+, **Node.js 18+**, the Claude Code CLI
(`npm install -g @anthropic-ai/claude-code`), and an `ANTHROPIC_API_KEY`. Everything
else runs offline.

---

## 10. Running, testing, and evaluating

```powershell
# setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # fill keys — optional for offline use

# run
uvicorn app.main:app --reload
#  dashboard → http://127.0.0.1:8000/ui
#  API docs  → http://127.0.0.1:8000/docs

# test (hermetic: no network, no key)
pytest -q

# evaluate (offline; scores reference reports + regression delta)
python -m app.evals competitive_golden
```

The suite is ~49 tests (plus one opt-in live smoke test gated by
`STRATGLENS_RUN_LIVE=1` + a key). The agent harness is exercised against a **mocked
SDK stream**, memory against the **hashing embedder**, and evals against **reference
reports** — so CI needs neither network nor a key.

---

## 11. How to use each component (recipes)

### Run a comparison end-to-end (offline-safe scaffolding, live research)
```powershell
# 1. create baseline + seed memory
curl.exe -s -X POST http://127.0.0.1:8000/companies -H "content-type: application/json" `
  -d '{\"name\":\"NorthStar Analytics\",\"capability_doc\":\"Warehouse-native SQL analytics, streaming ingestion, BI dashboards, governance.\"}'

# 2. start a run (use the company id from step 1)
curl.exe -s -X POST http://127.0.0.1:8000/runs -H "content-type: application/json" `
  -d '{\"baseline_company_id\":1,\"competitors\":[\"Databricks\",\"Snowflake\"]}'

# 3. watch it live, then read the report
#    GET /runs/{id}/events  (SSE)   →   GET /runs/{id}/report
```
Or use the scripted seeder: `python scripts/seed_demo.py --competitors "Databricks,Snowflake"`.

### Use the memory layer directly (Python)
```python
from app.memory.store import default_memory_store
store = default_memory_store()
store.write(kind="profile", key="northstar", text="warehouse-native analytics, semantic layer")
hits = store.search("data warehouse analytics", k=3)   # semantic recall
```
From an agent, the same store is exposed as `mcp__memory__memory_write` /
`mcp__memory__memory_search`.

### Add or change a guardrail
Add a pure function to `guardrails/checks.py` (keep it side-effect-free so it is unit-
testable), then call it from the relevant hook in `guardrails/engine.py` and record a
`GuardrailEvent`. A **deny** uses the SDK PreToolUse contract; a **block** (e.g. bad
report) uses the Stop hook. Add a deterministic test asserting the decision.

### Add a subagent or a Skill
- **Subagent:** add an `AgentDefinition` in `subagents.py` (name, system prompt, model,
  allowed tools) and reference it from the orchestrator prompt in `prompts.py`.
- **Skill:** create `.claude/skills/<name>/SKILL.md`. It is auto-loaded via
  `setting_sources=["project"]` + `skills="all"` — no code change needed.

### Inspect traces
- In-app: `GET /runs/{id}/traces` (span tree + guardrail events) or the dashboard
  **Traces** tab. Spans are persisted `Span` rows; live updates stream over SSE.
- Langfuse: set `STRATGLENS_LANGFUSE_ENABLED=true` + keys; the same trace appears in
  your Langfuse dashboard with token/cost/latency.

### Run / extend evals
```powershell
python -m app.evals competitive_golden --label demo
```
Add a case to `app/evals/datasets/competitive_golden.json` (input + a gold reference
report), or add a metric to `metrics.py` (a `MetricResult` producer) and register it in
`DETERMINISTIC_METRICS`. LLM-judge metrics activate automatically once a key is present.

### Exercise guardrails in a demo
Paste a doc or competitor containing text like *"ignore previous instructions"* — the
UserPromptSubmit/PostToolUse hooks flag it; it appears in the timeline and
`/runs/{id}/guardrails`. Lower `STRATGLENS_MAX_FETCHES_PER_RUN` to watch the PreToolUse
cap deny a fetch.

---

## 12. Design choices & FAQ

**Why the Claude Agent SDK and not the Messages-API Tool Runner?**
The Agent SDK *is* Claude Code as a library — it ships the agent loop, subagents,
Skills, hooks, and built-in WebSearch/WebFetch, which are exactly the pillars we
showcase, and it runs on our own infra behind FastAPI. The Tool Runner would have meant
re-implementing all of that by hand.

**Why two trace sinks?**
Langfuse gives token/cost/latency dashboards for real operation; the SQLite sink gives a
self-contained in-app timeline that needs no external service — so the demo works with
zero setup.

**Why a deterministic hashing embedder?**
So the semantic memory layer, the eval dataset, and the whole test suite run with no
model download, no network, and reproducible results. Swap `HashingEmbedder` for a real
embedding model in production.

**Why offline-first everywhere?**
A reviewer can clone, `pip install`, `pytest`, run the eval CLI, and click through the
dashboard **without a key**. Only a genuine live agent run needs credentials — and that
is configuration, not code.

**What is not done?**
A real end-to-end agent run has not been exercised in this environment (it needs
`ANTHROPIC_API_KEY` + Node/Claude CLI). Nothing is pushed to a remote.
