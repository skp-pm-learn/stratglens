# StratGlens

A multi-agent **competitive-intelligence** web app. Give it your own company's
capability profile plus 2–3 competitors, and it researches those competitors
from the public web and produces a structured comparison: capability overlaps,
**whitespace/gaps**, each competitor's **market position**, and recent
**news/signals** that may affect their roadmap.

It is also a showcase of agentic engineering: an agentic harness, Skills, memory
management, guardrails, observability/traces, and evaluation pipelines — all
first-class and surfaced through the API and UI.

## Stack

- **Harness/LLM:** Claude Agent SDK (`claude-agent-sdk`) + Claude models
- **API:** FastAPI (API-first, with a thin optional UI)
- **Web data:** Anthropic built-in WebSearch / WebFetch tools
- **Persistence:** SQLite (SQLModel) + Chroma (local vector store) for memory
- **Observability:** Langfuse traces + an in-app SQLite trace timeline
- **Evaluation:** custom golden-set harness (deterministic checks + LLM-as-judge)

## Prerequisites

- **Python 3.11+**
- **Node.js 18+** and the Claude Code CLI — the Claude Agent SDK drives the
  Claude Code runtime:

  ```powershell
  npm install -g @anthropic-ai/claude-code
  ```

- An **`ANTHROPIC_API_KEY`** (set `STRATGLENS_ANTHROPIC_API_KEY`, or run
  `ant auth login`). Only needed for live agent runs — the rest of the app and
  the full test suite run offline.
- *(Optional)* A **Langfuse** account (cloud or self-hosted) with public/secret
  keys for trace dashboards.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # then fill in keys
```

## Run

```powershell
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 and the interactive docs at http://127.0.0.1:8000/docs.

## Test

```powershell
pytest -q
```

The suite is hermetic — no network and no API key required (the agent harness is
exercised with a mocked SDK; a live end-to-end smoke test is opt-in).

## Layout

```
stratglens-api/
├── app/
│   ├── main.py          # FastAPI app factory + routers
│   ├── config.py        # settings (models, keys, db, caps)
│   ├── db.py            # async SQLModel engine/session
│   ├── models.py        # data model (companies, runs, spans, findings, evals, …)
│   ├── memory/          # SQLite + Chroma semantic memory layer
│   ├── agents/          # Claude Agent SDK harness, subagents, tools  (Phase 2)
│   ├── guardrails/      # SDK hooks + checks                          (Phase 3)
│   ├── observability/   # Langfuse + trace sink + SSE event bus       (Phase 4)
│   ├── evals/           # golden sets, runner, metrics, judges        (Phase 6)
│   └── routers/         # FastAPI routers (added per phase)
├── .claude/skills/      # agent Skills                                (Phase 2)
├── web/                 # thin React UI                               (Phase 7)
├── tests/
├── requirements.txt
└── README.md
```

See `C:\Users\skple\.claude\plans\` for the full phased build plan.
