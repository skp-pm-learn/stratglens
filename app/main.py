from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import DATA_DIR, ROOT_DIR, settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure data directories exist before anything touches the DB / vector store.
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    Path(settings.vector_dir).mkdir(parents=True, exist_ok=True)

    # Create database tables. Imported lazily so the module imports even before
    # the persistence layer's optional deps are installed.
    try:
        from app.db import init_db

        await init_db()
    except Exception:  # pragma: no cover - surfaced in logs, not fatal at import
        if settings.debug:
            raise

    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        description="StratGlens — multi-agent competitive-intelligence API.",
        lifespan=lifespan,
    )

    @app.get("/")
    def root():
        return {
            "name": settings.app_name,
            "status": "ok",
            "ui": "/ui",
            "docs": "/docs",
        }

    @app.get("/health")
    def health():
        return {"status": "healthy"}

    # Domain routers are registered as each phase lands them.
    _register_routers(app)

    # Thin static dashboard (served at /ui), if present.
    web_dir = ROOT_DIR / "web"
    if web_dir.is_dir():
        app.mount("/ui", StaticFiles(directory=str(web_dir), html=True), name="ui")

    return app


def _register_routers(app: FastAPI) -> None:
    """Attach feature routers that are available. Each is optional so partial
    builds still import and run."""
    from importlib import import_module

    for module_name in (
        "app.routers.companies",
        "app.routers.runs",
        "app.routers.traces",
        "app.routers.memory",
        "app.routers.guardrails",
        "app.routers.evals",
    ):
        try:
            module = import_module(module_name)
        except ModuleNotFoundError:
            continue
        router = getattr(module, "router", None)
        if router is not None:
            app.include_router(router)


app = create_app()
