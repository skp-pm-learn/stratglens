"""In-process MCP tools exposing the semantic memory store to the agents.

Registered under the MCP server name ``memory``, so the agent-facing tool names
are ``mcp__memory__memory_write`` and ``mcp__memory__memory_search``.
"""

from __future__ import annotations

from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool

from app.memory.store import MemoryStore

MEMORY_SERVER_NAME = "memory"
TOOL_MEMORY_WRITE = f"mcp__{MEMORY_SERVER_NAME}__memory_write"
TOOL_MEMORY_SEARCH = f"mcp__{MEMORY_SERVER_NAME}__memory_search"

_VALID_KINDS = (
    "capability_profile",
    "competitor_dossier",
    "research_note",
    "fact",
)

_WRITE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {
            "type": "string",
            "enum": list(_VALID_KINDS),
            "description": "Category of memory being stored.",
        },
        "key": {
            "type": "string",
            "description": "Stable key, e.g. the company or competitor name.",
        },
        "text": {
            "type": "string",
            "description": "The self-contained memory content to store.",
        },
    },
    "required": ["kind", "key", "text"],
}

_SEARCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "Natural-language search query."},
        "kind": {
            "type": "string",
            "enum": list(_VALID_KINDS),
            "description": "Optional filter to a single memory kind.",
        },
        "k": {"type": "integer", "description": "Max results to return (default 5)."},
    },
    "required": ["query"],
}


def build_memory_tools(store: MemoryStore):
    """Return the two SdkMcpTool objects bound to ``store`` (also handy for
    direct unit testing)."""

    @tool("memory_write", "Store a durable memory for later recall.", _WRITE_SCHEMA)
    async def memory_write(args: dict[str, Any]) -> dict[str, Any]:
        kind = args["kind"]
        if kind not in _VALID_KINDS:
            return _text(f"error: invalid kind '{kind}'. Valid: {_VALID_KINDS}")
        mem_id = store.write(kind=kind, key=args["key"], text=args["text"])
        return _text(f"stored memory id={mem_id} (kind={kind}, key={args['key']})")

    @tool(
        "memory_search",
        "Semantic search over stored memories; returns the closest matches.",
        _SEARCH_SCHEMA,
    )
    async def memory_search(args: dict[str, Any]) -> dict[str, Any]:
        kind = args.get("kind") or None
        k = int(args.get("k") or 5)
        hits = store.search(query=args["query"], kind=kind, k=k)
        if not hits:
            return _text("No matching memories found.")
        lines = [
            f"[{i + 1}] (kind={h.kind}, key={h.key}, score={h.score:.3f})\n{h.text}"
            for i, h in enumerate(hits)
        ]
        return _text("\n\n".join(lines))

    return memory_write, memory_search


def build_memory_server(store: MemoryStore):
    """Create the in-process MCP server config to pass to ClaudeAgentOptions."""
    memory_write, memory_search = build_memory_tools(store)
    return create_sdk_mcp_server(
        MEMORY_SERVER_NAME, "1.0.0", [memory_write, memory_search]
    )


def _text(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}
