"""Shared helpers for the HTML routes: templates, flash messages, redirects."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from .config import settings
from .models import CHANNELS, LEAD_STATUSES, MESSAGE_STATUSES, SOURCES
from .services.ai import TONES, provider_label

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _fmt_dt(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y, %H:%M")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return ""


templates.env.filters["dt"] = _fmt_dt
templates.env.globals.update(
    LEAD_STATUSES=LEAD_STATUSES, MESSAGE_STATUSES=MESSAGE_STATUSES, SOURCES=SOURCES,
    CHANNELS=CHANNELS, TONES=TONES, settings=settings, provider_label=provider_label,
)


def render(request: Request, name: str, status_code: int = 200, **ctx):
    ctx.setdefault("flash", request.query_params.get("msg", ""))
    ctx.setdefault("flash_level", request.query_params.get("level", "ok"))
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def redirect(url: str, msg: str = "", level: str = "ok") -> RedirectResponse:
    if msg:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}{urlencode({'msg': msg, 'level': level})}"
    return RedirectResponse(url, status_code=303)
