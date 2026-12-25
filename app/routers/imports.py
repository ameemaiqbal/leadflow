"""CSV import: upload -> preview (nothing saved yet) -> commit with duplicate choices."""
from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..config import BASE_DIR, settings
from ..database import get_db
from ..services import csv_import
from ..services.leads import ValidationError
from ..web import redirect, render

router = APIRouter()
UPLOAD_DIR = BASE_DIR / "data" / "imports"
SAMPLE = BASE_DIR / "data" / "sample_leads.csv"
TOKEN_RE = re.compile(r"^[a-f0-9]{32}$")


def _path(token: str):
    if not TOKEN_RE.match(token):  # prevents path traversal through the token
        raise HTTPException(404, "Import not found")
    p = UPLOAD_DIR / f"{token}.csv"
    if not p.exists():
        raise HTTPException(404, "Import expired. Please upload the file again.")
    return p


@router.get("/import")
def import_page(request: Request):
    return render(request, "import.html", error="")


@router.get("/import/sample.csv")
def sample_csv():
    return FileResponse(SAMPLE, media_type="text/csv", filename="sample_leads.csv")


@router.post("/import")
async def upload(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not (file.filename or "").lower().endswith(".csv"):
        return render(request, "import.html", 400, error="Please upload a .csv file.")
    content = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        return render(request, "import.html", 413, error=f"File is larger than {settings.max_upload_mb} MB.")
    try:
        text = csv_import.decode(content)
        preview = csv_import.build_preview(db, text)
    except ValidationError as e:
        return render(request, "import.html", 400, error=str(e))
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(16)
    (UPLOAD_DIR / f"{token}.csv").write_text(text, encoding="utf-8")
    return render(request, "import_preview.html", preview=preview, token=token, filename=file.filename)


@router.post("/import/{token}/commit")
def commit(token: str, duplicate_action: str = Form("skip"), likely_action: str = Form("skip"),
           db: Session = Depends(get_db)):
    path = _path(token)
    if duplicate_action not in ("skip", "merge") or likely_action not in ("skip", "merge", "import"):
        raise HTTPException(400, "Invalid option")
    # Re-check against the database at commit time, in case leads changed since the preview.
    preview = csv_import.build_preview(db, path.read_text(encoding="utf-8"))
    summary = csv_import.commit_import(db, preview, duplicate_action, likely_action)
    path.unlink(missing_ok=True)
    return redirect(
        "/leads?sort=newest",
        f"Import done: {summary.created} added, {summary.merged} merged into existing leads, "
        f"{summary.skipped} skipped, {summary.invalid} invalid.",
    )
