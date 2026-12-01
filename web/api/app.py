"""
web.api.app — FastAPI Application Entry Point

OpenSource Clipping Studio — Web GUI Backend

Run with:
    uvicorn web.api.app:app --host 0.0.0.0 --port 8000 --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
import os
from pathlib import Path
import signal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

if os.environ.get("PYTHON_DOTENV_DISABLED") != "1":
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    except Exception:
        pass

from scripts.studio_logging import configure_logging, log_event

from .routes import jobs, files, settings, schedule, images
from . import worker
from .logging_middleware import RequestLoggingMiddleware

_DASHBOARD_DIST = Path(__file__).resolve().parents[1] / "dashboard" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup/shutdown lifecycle."""
    log_path = configure_logging(role="api")
    log_event("api.startup.started", component="api", stage="startup")
    print("🚀 OpenSource Clipping Studio — Backend starting...")
    if log_path is not None:
        print(f"Studio diagnostic log: {log_path}", flush=True)
    log_event("api.startup.completed", component="api", stage="startup")
    try:
        yield
    finally:
        log_event("api.shutdown.started", component="api", stage="shutdown")
        try:
            await worker.cancel_all_jobs()
        except BaseException as exc:
            log_event("api.shutdown.failed", component="api", stage="shutdown", level="ERROR", error=exc)
            raise
        else:
            log_event("api.shutdown.completed", component="api", stage="shutdown")
        finally:
            print("👋 Backend shutting down...")


app = FastAPI(
    title="OpenSource Clipping Studio",
    description="AI Auto-Clipper & Teaser Generator — Web GUI API",
    version="1.13.0",
    lifespan=lifespan,
)

# CORS — allow any preview/dev origin (API uses no browser cookies)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)
app.add_middleware(RequestLoggingMiddleware)

# Routes
app.include_router(jobs.router)
app.include_router(files.router)
app.include_router(settings.router)
app.include_router(schedule.router)
app.include_router(images.router)


@app.get("/api/info")
async def api_info():
    return {
        "name": "OpenSource Clipping Studio",
        "version": "1.13.0",
        "docs": "/docs",
        "health": "/api/health",
        "ready": "/api/ready",
    }


@app.post("/api/shutdown")
async def shutdown_server():
    """Trigger graceful shutdown of the FastAPI server."""
    log_event("api.shutdown.requested", component="api", stage="shutdown")
    # Send SIGINT to own process to trigger uvicorn graceful shutdown
    async def _shutdown():
        await asyncio.sleep(0.5)
        os.kill(os.getpid(), signal.SIGINT)
    
    asyncio.create_task(_shutdown())
    return {"status": "shutting down", "message": "Server is stopping..."}


if (_DASHBOARD_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_DASHBOARD_DIST / "assets")), name="dashboard-assets")


@app.api_route("/", methods=["GET", "HEAD"])
async def root():
    index_file = _DASHBOARD_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return await api_info()


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path in {"api", "docs", "redoc", "openapi.json"}:
        from starlette.routing import Match
        probe_scope = {"type": "http", "method": "GET", "path": f"/{full_path}"}
        for route in app.router.routes:
            if getattr(route, "endpoint", None) is spa_fallback:
                continue
            match, _ = route.matches(probe_scope)
            if match == Match.PARTIAL:
                raise HTTPException(status_code=405, detail="Method Not Allowed")
        raise HTTPException(status_code=404, detail="Not found")
    index_file = _DASHBOARD_DIST / "index.html"
    if index_file.is_file():
        candidate = (_DASHBOARD_DIST / full_path).resolve()
        if candidate.is_file() and _DASHBOARD_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="Not found")
