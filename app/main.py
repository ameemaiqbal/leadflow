"""FastAPI application entry point.

Run:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import base64
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import init_db
from .routers import api, dashboard, followups, imports, leads, messages


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="LeadFlow: Smart Lead Management & Outreach",
    description="Manage leads, find duplicates, prioritise with clear reasons, "
                "draft AI outreach with human approval, and track follow-ups.",
    version="1.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # Optional HTTP Basic login, enabled when APP_USERNAME and APP_PASSWORD are set.
    if settings.app_username and settings.app_password and not request.url.path.startswith("/static"):
        ok = False
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                user, _, pwd = base64.b64decode(header[6:]).decode().partition(":")
                ok = secrets.compare_digest(user, settings.app_username) and \
                    secrets.compare_digest(pwd, settings.app_password)
            except (ValueError, UnicodeDecodeError):
                ok = False
        if not ok:
            return Response("Login required", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="LeadFlow"'})
    # Block oversized uploads before they are read into memory.
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > settings.max_upload_mb * 1024 * 1024:
        return Response(f"Upload too large (max {settings.max_upload_mb} MB)", status_code=413)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


for module in (dashboard, leads, imports, messages, followups, api):
    app.include_router(module.router)
