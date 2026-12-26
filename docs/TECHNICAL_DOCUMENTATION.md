# LeadFlow: Technical Documentation

Project 01, Smart Lead Management & Outreach · DigiHust Internship · Ameema Iqbal (DGH2600172)

## 1. Problem

Small businesses usually manage prospects in spreadsheets and personal inboxes. The same
lead gets entered twice, nobody knows which leads deserve attention first, outreach emails
are either generic or written from scratch, and follow-ups are forgotten. AI can help write
messages, but an unchecked AI can invent facts ("congrats on your recent funding") or send
something nobody approved, which damages trust and can break marketing rules.

## 2. Solution

LeadFlow is a single web app that covers the whole path from a raw list to a tracked
conversation:

1. **Capture**: add a lead by hand or import a CSV with a preview step.
2. **Clean**: validate, normalise and block or flag duplicates.
3. **Prioritise**: score each lead 0-100 with a reason for every point.
4. **Draft**: generate a message from the lead's verified fields only, then fact-check it.
5. **Approve**: a human edits, approves, holds or rejects. Nothing leaves without approval.
6. **Send or export**: SMTP if configured, otherwise .eml / mail app / CSV.
7. **Follow up**: the system schedules the next touch and records the whole history.

## 3. Architecture

```
 Browser (HTML forms)            Other tools (n8n, web forms, scripts)
        │                                   │
        ▼                                   ▼
 ┌──────────────────────── FastAPI app (app/main.py) ─────────────────────────┐
 │ middleware: optional Basic login · upload size limit · security headers     │
 │                                                                             │
 │ routers/  dashboard · leads · imports · messages · followups · api (/api)   │  HTTP only:
 │                │ parse form, call a service, redirect or render             │  no business rules
 │                ▼                                                            │
 │ services/  normalize → dedupe → scoring        csv_import                   │  all business rules
 │            leads (create/update/merge/status/unsubscribe/follow-ups/log)    │  live here, so UI,
 │            ai (providers, prompts, offline templates, fact check)           │  API and tests use
 │            outreach (approval state machine, SMTP, .eml/CSV export) · stats │  the same code
 │                │                                                            │
 │ models.py  SQLAlchemy ORM ──► SQLite file data/leads.db                     │
 └─────────────────────────────────────────────────────────────────────────────┘
                 │ (only when AI_PROVIDER is not offline)
                 ▼
      Gemini API / Groq API / local Ollama
```

**Layering rule:** routers never change data directly in ways that skip a rule. For example,
`outreach.mark_sent_manually()` itself refuses an unapproved message, so a hand-crafted POST
request cannot bypass the approval step.

### Data model

| Table | Key columns | Notes |
|---|---|---|
| `leads` | name, email, phone, job_title, company, website, industry, company_size, city, country, source, tags, notes, status, score, priority, score_reasons (JSON), summary | plus normalised keys `email_norm`, `phone_norm`, `domain_norm` (indexed) used for duplicate checks |
| `messages` | lead_id, channel, kind (initial/follow_up), tone, subject, body, status, generated_by, facts_used (JSON), warnings (JSON), reviewer_note, edited, approved_at, sent_at, sent_via | full audit of what the AI saw and what the human changed |
| `activities` | lead_id, type, description, created_at | communication history and audit trail |
| `followups` | lead_id, due_date, note, done, completed_at | state (overdue/today/upcoming/done) is computed from the date |
| `suppressions` | email_norm (unique), reason | do-not-contact list; survives lead deletion |

Lead statuses: `new → contacted → replied → qualified → won / lost`, plus `unsubscribed`.
`LEAD_STATUSES` in `.env` sets their order and adds your own (e.g. `meeting`). These 7 are used by
the code (scoring, dashboard, automatic moves, unsubscribe), so they are added back if left out.

Message states:

```
 draft ──approve──► approved ──send / mark sent──► sent (final, read-only)
   │  ▲               │  │
   │  └──edit─────────┘  └──hold──► on_hold ──approve──► approved
   ├──hold──► on_hold
   └──reject─► rejected ──reopen──► draft
```

## 4. Data flow

**CSV import.** Upload → decode (UTF-8, falls back to cp1252/latin-1) → map headers by alias →
for each row: clean and validate → check suppression list → compare with earlier rows in the
same file → compare with saved leads → classify as `new`, `duplicate`, `likely_duplicate`,
`in_file_duplicate`, `invalid` or `suppressed`. The file is kept under a random 32-hex token
in `data/imports/`. On commit the preview is **rebuilt** (the database may have changed),
the user's choices are applied (skip / merge / import anyway), every created lead is scored
and logged, and the temporary file is deleted.

**Message generation.** `build_facts(lead)` collects the non-empty, stored fields (name,
title, company, industry, size, location, website, source, notes; never email or phone) →
the facts plus our business description go to the provider with a strict system prompt asking
for JSON `{subject, body}` → if the provider errors or returns bad JSON, the offline template
is used and a warning is recorded → `grounding_check()` scans the result → the unsubscribe
line is appended → saved as `draft` with `facts_used` and `warnings`.

**Sending.** Approve (blocked for unsubscribed leads) → send by SMTP, or export and press
"I sent it" → message becomes `sent`, the lead moves from `new` to `contacted`, open
follow-ups are closed, and a new follow-up is scheduled `FOLLOWUP_DAYS` later. Logging a
reply moves the lead to `replied` and closes its follow-ups.

## 5. Technology choices

| Need | Choice | Why | Alternatives considered |
|---|---|---|---|
| Web framework | FastAPI | One app serves pages and a typed JSON API with free Swagger docs; easy to test with `TestClient` | Flask (no built-in validation/docs), Django (heavier than needed), Streamlit (fast, but hard to build a real multi-page workflow and an API) |
| UI | Jinja2 + CSS, no JS framework | Nothing to build or install, works offline, every page is plain HTML that is easy to explain | React/Next.js would need a second project and a build step |
| Database | SQLite via SQLAlchemy 2 | Zero setup for the reviewer; SQLAlchemy keeps the door open to PostgreSQL | PostgreSQL/MongoDB need a running server |
| Fuzzy matching | RapidFuzz `token_sort_ratio` | Fast, MIT, handles swapped word order ("Khan Ali") and small typos | difflib (slower, weaker), ML entity resolution (overkill) |
| Scoring | Transparent rules | Must be explainable, repeatable, free and testable; brief asks for "clear reasoning" | Asking an LLM for a score: not repeatable, hard to justify, costs API calls |
| AI text | Gemini / Groq free tiers, Ollama, offline | No paid tool required; provider switch is one env variable; the offline mode keeps the demo reliable | OpenAI (paid), a single hard-coded provider |
| Sending | Export first, optional SMTP | The brief allows draft/export when no official integration; SMTP works with any mailbox via App Password | Gmail API (OAuth setup is heavy for a reviewer) |

## 6. Scoring rules

Score = sum of the points below, clamped to 0-100. Priority: **High ≥ 70**, **Medium 40-69**, **Low < 40**.

| Factor | Points |
|---|---|
| Job title: CEO/Founder/Owner/Chief/President/MD/Partner | +25 |
| Job title: VP/Director/Head | +18 |
| Job title: Manager/Lead/Supervisor | +10 |
| Other job title / none | +4 / 0 |
| Industry is in `TARGET_INDUSTRIES` / other / unknown | +20 / +5 / 0 |
| Company size inside ideal range / smaller / larger / unknown | +15 / +5 / +8 / 0 |
| Source: referral or inbound / website / event / linkedin / cold list or other | +15 / +12 / +8 / +5 / +2 |
| Notes contain interest words (interested, demo, pricing, quote, budget, looking for, urgent…) | +10 |
| Status replied / qualified | +10 / +15 |
| Valid business email / free-mail address / no valid email | +6 / +2 / −5 |
| Has phone / has website | +2 / +2 |
| Status unsubscribed | score forced to 0 |
| Status lost | priority forced to Low |

Every rule that fires is stored with its points and text and shown on the lead page.

## 7. Duplicate rules

| Rule | Confidence | Behaviour |
|---|---|---|
| Same email after trim + lower-case | exact | blocked on add/edit/API; skipped or merged on import |
| Same phone, comparing the last 10 digits | exact | same as above |
| Same company domain (website, else non-free email domain) and person names ≥ 85% similar | likely | add needs a "this is a different person" tick; import lets you skip, merge or import |
| Company names ≥ 90% similar (after removing Ltd/Pvt/Inc…) and names ≥ 85% similar | likely | same as above |

Free mailbox domains (gmail.com, outlook.com…) are never treated as a company domain, so two
different "Ali Khan"s on Gmail are not merged.

## 8. Not inventing facts

1. The model only receives stored fields; it cannot see the web.
2. The system prompt forbids news, numbers, achievements, funding, awards, mutual
   connections, past meetings and stated pain points, and forbids placeholders.
3. `grounding_check()` then flags: numbers not present in the facts (meeting lengths like
   "15-minute" excepted), links and email addresses not in the facts, risky phrases
   ("congratulations", "I saw your", "funding", "award", "as we discussed"…) not supported by
   the notes, and unfilled placeholders like `[Name]`. The check also runs after every human
   edit.
4. The reviewer sees the warnings and the exact facts given to the AI next to the draft.

This is a safety net, not a guarantee: a fluent but subtly wrong sentence with no number or
keyword can still pass, which is why approval stays mandatory.

## 9. Security and privacy

- **Secrets** only in `.env`, which is git-ignored; `.env.example` holds placeholders. API keys
  go in request headers, never in URLs or logs.
- **No sending without approval**, enforced in `services/outreach.py`, covered by tests.
- **Daily sending limit** (`DAILY_SEND_LIMIT`, default 50): counts messages marked sent since
  midnight, email and LinkedIn together. At the limit, SMTP, `.eml` and CSV export are refused and
  the message page hides the send options. "I sent it, mark as sent" still works, because that
  message has already gone out and the history must be true.
- **Unsubscribe**: suppression list blocks drafts, approval, sending and future imports;
  cancels open follow-ups and rejects unsent drafts; kept even if the lead is deleted.
  Emails carry an opt-out line and a `List-Unsubscribe` header.
- **Injection**: SQLAlchemy parameterised queries; Jinja2 auto-escaping (tested with a
  `<script>` name); CSV exports prefix cells starting with `= + - @` to stop spreadsheet
  formula injection; website links get `https://` so `javascript:` URLs cannot run, and open
  with `rel="noopener noreferrer"`.
- **Uploads**: `.csv` only, size limit (`MAX_UPLOAD_MB`) checked before and after reading,
  row limit 5000, import tokens validated against `^[a-f0-9]{32}$` to stop path traversal.
- **Access**: optional HTTP Basic login with constant-time comparison. Security headers:
  `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`.
- **Data minimisation**: the AI never receives email addresses or phone numbers.
- Only synthetic data ships with the project (`.example` domains).

## 10. Testing

`python -m pytest -v` runs the suite against a fresh temporary database per test, in offline
AI mode with SMTP disabled. See [TESTING.md](TESTING.md) for the list and the latest result.

## 11. Limitations (honest)

- **Single user, no roles.** There is one optional shared login; no per-user audit or
  permission levels. CSRF protection is not implemented, so it should run on localhost or
  behind the login, not on the open internet.
- **Duplicate scan is O(n)** per check (fuzzy rules compare against every lead). Fine for a few
  thousand leads; beyond that it needs blocking keys or a search index.
- **Fact check is heuristic.** It catches numbers, links, emails, placeholders and listed
  phrases, not every possible false statement.
- **No inbox integration.** Replies are logged by hand; bounces are not detected. SMTP send is
  synchronous and has no retry queue. There is a daily limit but no pause between messages.
- **The daily limit counts messages marked as sent.** Files exported but not yet marked as sent are
  not counted, so when sending by hand the limit only works if each send is marked.
- **Your own statuses are labels.** They add no score points and are not counted in the reply rate.
  Settings are read at start, so restart the app after changing `.env`.
- **Free Gemini tier can be busy.** On HTTP 503 the app tries 3 times in total (waits 2s, then 4s)
  and then uses the offline template. A longer outage still ends in the template. The page waits
  during the retries (up to 6 extra seconds per draft, so about 30 for a bulk run of 5), and
  saving something in another tab during a bulk run can fail because SQLite allows one writer.
  Only Gemini 503 is retried: 429 (rate limit), Groq and Ollama errors are not.
- **LLM output varies** and free tiers have rate limits; the offline fallback keeps the app
  working but its text is template-based.
- **Lead enrichment** (looking up company data online) is deliberately not done, to avoid
  scraping and unverified facts.
- **No database migrations** (Alembic); schema changes on an existing database need a reset.
- Flash messages are passed in the URL, so a crafted link could show misleading (escaped) text.

## 12. Future work

- IMAP polling to log replies and bounces automatically, and a send queue with retries.
- Multi-user accounts with roles (reviewer vs sender) and CSRF tokens.
- Alembic migrations and a PostgreSQL deployment (Docker Compose).
- Learn scoring weights from won/lost outcomes once there is enough real history.
- Sequences (multi-step follow-up plans) and A/B testing of subject lines.
- n8n workflow that posts website form submissions to `POST /api/leads`.
