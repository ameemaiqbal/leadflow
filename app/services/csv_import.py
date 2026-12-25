"""CSV import in two steps: preview (nothing saved) -> commit (user chooses what to do
with duplicates). Column names are matched flexibly, e.g. 'Email Address' -> email."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from . import dedupe
from .dedupe import Keys, Match
from .leads import ValidationError, clean_lead_data, create_lead, is_suppressed, merge_into
from ..models import Lead

HEADER_ALIASES = {
    "first_name": ["first name", "firstname", "first", "given name"],
    "last_name": ["last name", "lastname", "last", "surname", "family name"],
    "full_name": ["name", "full name", "contact name", "contact"],
    "email": ["email", "email address", "e-mail", "mail"],
    "phone": ["phone", "phone number", "mobile", "contact number", "tel", "telephone"],
    "job_title": ["job title", "title", "designation", "position", "role"],
    "company": ["company", "company name", "organization", "organisation", "business"],
    "website": ["website", "url", "company website", "web"],
    "industry": ["industry", "sector", "vertical"],
    "company_size": ["company size", "employees", "size", "employee count", "no of employees"],
    "country": ["country"],
    "city": ["city", "location"],
    "source": ["source", "lead source"],
    "tags": ["tags", "category", "categories", "segment"],
    "notes": ["notes", "note", "comments", "description"],
}


def _norm_header(h: str) -> str:
    return re.sub(r"[_\-]+", " ", (h or "").strip().lower())


def map_headers(headers: list[str]) -> dict[str, str]:
    """Return {csv_header: field_name} for headers we recognise."""
    mapping = {}
    for h in headers:
        key = _norm_header(h)
        for fld, aliases in HEADER_ALIASES.items():
            if key == fld.replace("_", " ") or key in aliases:
                mapping[h] = fld
                break
    return mapping


@dataclass
class RowResult:
    row: int  # 1-based data row number (header is row 0)
    data: dict
    status: str  # new | duplicate | likely_duplicate | in_file_duplicate | invalid | suppressed
    message: str = ""
    matches: list[Match] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        d = self.data
        name = f"{d.get('first_name', '')} {d.get('last_name', '')}".strip()
        return name or d.get("company", "") or d.get("email", "") or f"Row {self.row}"


@dataclass
class Preview:
    headers: list[str]
    mapping: dict[str, str]
    rows: list[RowResult]

    def count(self, status: str) -> int:
        return sum(1 for r in self.rows if r.status == status)


def decode(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValidationError("Could not read the file. Please save it as UTF-8 CSV.")


def build_preview(db: Session, text: str, max_rows: int = 5000) -> Preview:
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames or []
    mapping = map_headers(headers)
    if "email" not in mapping.values() and "phone" not in mapping.values():
        raise ValidationError("The CSV needs an 'email' or 'phone' column. Found: " + ", ".join(headers))

    rows: list[RowResult] = []
    seen: list[tuple[int, Keys]] = []
    for i, raw in enumerate(reader, start=1):
        if i > max_rows:
            raise ValidationError(f"Too many rows (limit {max_rows}). Split the file.")
        data = {fld: raw.get(h, "") for h, fld in mapping.items()}
        if data.get("full_name") and not (data.get("first_name") or data.get("last_name")):
            parts = data["full_name"].strip().split(" ", 1)
            data["first_name"] = parts[0]
            data["last_name"] = parts[1] if len(parts) > 1 else ""
        data.pop("full_name", None)
        if not any((v or "").strip() for v in data.values()):
            continue  # skip blank lines silently
        try:
            cleaned = clean_lead_data(data)
        except ValidationError as e:
            rows.append(RowResult(i, data, "invalid", str(e)))
            continue

        if is_suppressed(db, cleaned["email"]):
            rows.append(RowResult(i, cleaned, "suppressed", "Email is on the do-not-contact list"))
            continue

        keys = Keys.from_data(cleaned)
        in_file = next(((r, dedupe.compare(keys, k)) for r, k in seen if dedupe.compare(keys, k)), None)
        if in_file:
            r, (conf, reason) = in_file
            rows.append(RowResult(i, cleaned, "in_file_duplicate", f"{reason} as row {r} in this file",
                                  [Match(conf, reason, row=r)]))
            continue
        seen.append((i, keys))

        matches = dedupe.find_duplicates(db, cleaned)
        if matches and matches[0].confidence == "exact":
            rows.append(RowResult(i, cleaned, "duplicate", matches[0].reason, matches))
        elif matches:
            rows.append(RowResult(i, cleaned, "likely_duplicate", matches[0].reason, matches))
        else:
            rows.append(RowResult(i, cleaned, "new"))
    return Preview(headers, mapping, rows)


@dataclass
class ImportSummary:
    created: int = 0
    merged: int = 0
    skipped: int = 0
    invalid: int = 0
    lead_ids: list[int] = field(default_factory=list)


def commit_import(db: Session, preview: Preview, duplicate_action: str = "skip",
                  likely_action: str = "skip") -> ImportSummary:
    """duplicate_action: skip | merge.  likely_action: skip | merge | import."""
    s = ImportSummary()
    for r in preview.rows:
        if r.status == "new":
            lead = create_lead(db, r.data, how="imported")
            s.created += 1
            s.lead_ids.append(lead.id)
        elif r.status in ("duplicate", "likely_duplicate"):
            action = duplicate_action if r.status == "duplicate" else likely_action
            if action == "merge" and r.matches and r.matches[0].lead_id:
                existing = db.get(Lead, r.matches[0].lead_id)
                merge_into(db, existing, r.data)
                s.merged += 1
            elif action == "import" and r.status == "likely_duplicate":
                lead = create_lead(db, r.data, how="imported")
                s.created += 1
                s.lead_ids.append(lead.id)
            else:
                s.skipped += 1
        elif r.status == "invalid":
            s.invalid += 1
        else:
            s.skipped += 1
    db.commit()
    return s
