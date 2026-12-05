# StratGlens — Architecture

StratGlens is an API-first, multi-agent competitive-intelligence system built on
the **Claude Agent SDK**. Given a baseline company's capability profile and 2–3
competitors, it researches the competitors from the public web and produces a
cited comparison (overlaps, whitespace, market position, news signals). It is
also a showcase of agentic engineering concerns made first-class.

## Request → run flow

```
Browser (/ui) ──REST + SSE──► FastAPI (app/)
   │  POST /companies  (baseline + capability doc → profile + memory seed)
   │  POST /runs       (baseline + competitors → background run)
   ▼
comparison_service.run_comparison
   ├─ GuardrailEngine  (hooks: UserPromptSubmit / PreToolUse / PostToolUse / Stop)
   ├─ RunTracer        (SQLite spans + guardrail rows, live SSE, Langfuse)
   └─ harness.run_agent → claude_agent_sdk.query(options)
        ├─ orchestrator (system prompt + Task + web tools + memory tools + Skills)
        ├─ subagents: baseline-profiler, competitor-researcher, news-analyst,
        │             comparison-analyst, report-synthesizer
        └─ memory MCP server (memory_write / memory_search) ↔ SQLite + Chroma
   ▼
parse_report → Report + Findings + NewsSignals + Sources (SQLite)
   ▼
GET /runs/{id}/report · /findings · /traces · /guardrails · /events (SSE)
```

## Showcase pillars → code

| Pillar | Where |
|---|---|
| Agentic harness | `app/agents/harness.py` (`build_options`, `run_agent`) |
| Subagents | `app/agents/subagents.py` (5 `AgentDefinition`s) |
| Skills | `.claude/skills/*/SKILL.md` (loaded via `setting_sources=["project"]`, `skills="all"`) |
| Memory management | `app/memory/store.py` + `app/agents/tools.py` (SQLite rows + Chroma vectors, exposed as MCP tools) |
| Guardrails | `app/guardrails/` (`checks.py` pure checks + `engine.py` SDK hooks) |
| Observability / traces | `app/observability/` (`events.py` bus/SSE, `tracing.py` SQLite sink + Langfuse) |
| Evaluation pipeline | `app/evals/` (`metrics.py`, `judges.py`, `runner.py`, `datasets/`) |

## Data model (`app/models.py`, SQLModel)

`Company` · `CapabilityProfile` / `Capability` · `Source` · `Run` · `Span` ·
`Finding` · `NewsSignal` · `Report` · `MemoryItem` · `GuardrailEvent` ·
`EvalRun` / `EvalResult`.

## API surface

| Method | Path | Purpose |
|---|---|---|
| POST | `/companies` | Create baseline + seed capability profile into memory |
| GET | `/companies`, `/companies/{id}/profile` | Read companies / profile |
| POST | `/runs` | Start a comparison (1–3 competitors) in the background |
| GET | `/runs`, `/runs/{id}` | List / get run status + rollups |
| GET | `/runs/{id}/report` | Final markdown report |
| GET | `/runs/{id}/findings` | Structured findings + news signals |
| GET | `/runs/{id}/traces` | Persisted span timeline + guardrail events |
| GET | `/runs/{id}/guardrails` | Guardrail events for a run |
| GET | `/runs/{id}/events` | **SSE** live timeline |
| GET | `/memory/search`, `/memory/stats` | Semantic memory search / stats |
| POST | `/evals/run` | Run an eval dataset (metrics + judges) |
| GET | `/evals`, `/evals/{id}` | List / get eval runs + results |

## Design choices

- **Claude Agent SDK, not the Messages-API Tool Runner.** The SDK ships the
  agent loop, subagents, Skills, hooks, and built-in WebSearch/WebFetch — exactly
  the pillars we showcase — and runs on our own infra behind FastAPI.
- **Guardrails as hooks.** PreToolUse denies (caps, domain policy); PostToolUse
  warns on untrusted fetched content; Stop validates the report. Every decision
  is recorded and streamed.
- **Two trace sinks.** Langfuse for token/cost/latency dashboards; a SQLite sink
  for a self-contained in-app timeline that needs no external service.
- **Offline-first.** Deterministic embedder, reference-report eval dataset, and
  mocked-SDK tests mean the whole suite and the eval CLI run with no network and
  no API key. Live agent runs need `ANTHROPIC_API_KEY` + Node/Claude CLI.
