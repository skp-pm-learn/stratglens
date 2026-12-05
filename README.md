# StratGlens

A multi-agent **competitive-intelligence** web app. Give it your own company's
capability profile plus 2–3 competitors, and it researches those competitors
from the public web and produces a structured, cited comparison: capability
**overlaps**, **whitespace/gaps**, each competitor's **market position**, and
recent **news/signals** that may affect their roadmap.

It is also a working showcase of agentic engineering — an agentic harness,
Skills, memory management, guardrails, observability/traces, and evaluation
pipelines — all first-class and surfaced through the API and a thin dashboard.

## Stack

- **Harness / LLM:** Claude Agent SDK (`claude-agent-sdk`) + Claude models
- **API:** FastAPI (API-first) with a single-file dashboard at `/ui`
- **Web data:** Anthropic built-in WebSearch / WebFetch tools
- **Persistence:** SQLite (SQLModel) + Chroma (local vector store) for memory
- **Observability:** Langfuse traces + an in-app SQLite trace timeline (SSE)
- **Evaluation:** custom golden-set harness (deterministic metrics + LLM-as-judge)

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design and the pillar→code
map, and [docs/DEMO.md](docs/DEMO.md) for a walkthrough.

## Prerequisites

- **Python 3.11+**
- For **live agent runs**: **Node.js 18+** and the Claude Code CLI
  (`npm install -g @anthropic-ai/claude-code`), plus an **`ANTHROPIC_API_KEY`**.
  Everything else — the API, the dashboard, the eval pipeline, and the full test
  suite — runs offline with no key.
- *(Optional)* A **Langfuse** account (cloud or self-hosted) for trace dashboards.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # then fill in keys (optional for offline use)
```

## Run

```powershell
uvicorn app.main:app --reload
```

- Dashboard: http://127.0.0.1:8000/ui
- API docs: http://127.0.0.1:8000/docs

## Test

```powershell
pytest -q
```

Hermetic — no network, no API key. The agent harness is exercised against a
mocked SDK; one live end-to-end smoke test is opt-in
(`STRATGLENS_RUN_LIVE=1` + a key).

## Evaluate

```powershell
python -m app.evals competitive_golden
```

Scores the golden dataset's reference reports and records an `EvalRun` with a
regression delta vs the previous run. Also available at `POST /evals/run`.

## API (selected)

| Method | Path | Purpose |
|---|---|---|
| POST | `/companies` | Baseline company + capability doc → profile + memory |
| POST | `/runs` | Start a comparison (1–3 competitors) in the background |
| GET | `/runs/{id}` · `/report` · `/findings` | Status, cited report, structured findings |
| GET | `/runs/{id}/events` | **SSE** live agent timeline |
| GET | `/runs/{id}/traces` · `/guardrails` | Persisted spans + guardrail decisions |
| GET | `/memory/search` | Semantic memory search |
| POST | `/evals/run` · GET `/evals` | Eval runs + results |

## Layout

```
stratglens-api/
├── app/
│   ├── main.py          # app factory + routers + /ui mount
│   ├── config.py        # settings (models, keys, db, caps)
│   ├── db.py / models.py / schemas.py
│   ├── agents/          # Claude Agent SDK harness, subagents, prompts, memory tools
│   ├── memory/          # SQLite + Chroma semantic memory layer
│   ├── guardrails/      # pure checks + SDK hook engine
│   ├── observability/   # event bus/SSE + SQLite trace sink + Langfuse
│   ├── evals/           # metrics, judges, runner, CLI, datasets/
│   ├── comparison*.py   # report parsing + run orchestration
│   └── routers/         # companies, runs, traces, memory, guardrails, evals
├── .claude/skills/      # agent Skills
├── web/index.html       # thin dashboard
├── samples/             # sample baseline capability doc
├── scripts/seed_demo.py # optional demo seeder
├── docs/                # ARCHITECTURE.md, DEMO.md
└── tests/
```
