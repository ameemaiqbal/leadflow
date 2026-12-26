# LeadFlow: Smart Lead Management & Outreach

DigiHust Internship · Project 01 · Ameema Iqbal (DGH2600172)

LeadFlow is one web application that helps a small sales team turn a list of potential
clients into customers. It stores leads, stops duplicate records, scores each lead with
clear reasons, writes personalised outreach drafts from verified data only, makes a human
approve every message before it goes out, and tracks replies and follow-ups.

![Dashboard](docs/screenshots/dashboard.png)

## Demo video

Demo of the real app, recorded on 26 Dec 2026 (Google Drive): https://drive.google.com/file/d/1DisZG6xi6ByT8ozOWh4FKrMv8YET1Maa/view?usp=sharing

## Features

| Brief requirement | How LeadFlow does it |
|---|---|
| Add leads manually and import CSV | Form with validation; CSV upload with a **preview step** (nothing saved until you confirm) and flexible column matching ("Email Address" → email) |
| Store, categorise, filter, track status | Company/contact fields, industry, tags, source, 7-stage status pipeline (add your own statuses in `.env`); search + 6 filters + sort; CSV export of any filtered view |
| Detect and prevent duplicates | Exact match on email (case-insensitive) or phone (format-insensitive) is **blocked**; fuzzy match on name + company/domain needs **confirmation**; duplicates inside one CSV are caught; "Find duplicates" page merges records that were saved anyway |
| Summaries and prioritisation with clear reasoning | Rule-based score 0-100, every point shown with its reason (e.g. "+25 Decision maker: job title is 'CEO'"); High/Medium/Low; AI or offline summary with a suggested next step |
| Custom drafts from verified information | AI gets **only** the stored fields as facts; the prompt forbids inventing anything; an automatic **fact check** flags numbers, links, emails, placeholders and "congrats on your funding"-style claims not backed by the data |
| Edit, approve, reject, hold before sending | Review queue with draft / on hold / approved / rejected / sent; editing an approved message sends it back for re-approval; rules enforced in the service layer, not just the UI |
| Send or export | Optional SMTP (Gmail App Password etc.), otherwise **.eml download**, "open in mail app", copy text, or **CSV export** of all approved messages, then "mark as sent"; daily sending limit (50 by default) |
| Communication history and follow-ups | Timeline per lead (auto + manual: notes, calls, meetings, replies); follow-up auto-scheduled after each send; overdue/today/upcoming view; snooze; logging a reply closes open follow-ups |
| Dashboard | Totals, priority split, approval queue, overdue follow-ups, reply rate, pipeline/source/industry bars, best uncontacted leads, recent activity |

Extras: unsubscribe / do-not-contact list that also blocks future imports, bulk "draft for
top N leads", lead merge, a JSON API with Swagger docs at `/docs`, optional login, and
offline mode so the app works with no API key and no internet.

## Tech stack (all free)

- **Python 3.11+ / FastAPI**: one process serves both the HTML pages and a JSON API.
- **SQLite + SQLAlchemy 2**: a single database file, no server to install. Switching to PostgreSQL is a `DATABASE_URL` change.
- **Jinja2 templates + plain CSS**: server-rendered pages, no frontend build step, no CDN.
- **RapidFuzz**: fast fuzzy string matching for duplicate detection.
- **AI (pluggable)**: Google Gemini free tier, Groq free tier, a local Ollama model, or the built-in offline templates.
- **pytest + Faker**: tests and reproducible synthetic data.

Why these choices are explained in [docs/TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md#5-technology-choices).

## Setup

Requirements: Python 3.11 or newer.

```bash
git clone https://github.com/ameemaiqbal/leadflow.git leadflow && cd leadflow
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env   (optional, see Configuration)
```

## Run

```bash
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. The database file `data/leads.db` is created on first start.

Optional demo data (synthetic):

```bash
python scripts/seed_demo.py           # imports 60 sample leads and simulates some activity
python scripts/seed_demo.py --reset   # wipe and start again
```

Or start empty and use **Import CSV** with `data/sample_leads.csv`, then import
`data/sample_leads_batch2.csv` to see duplicate detection against saved leads.

## Configuration

All settings live in `.env` (see [.env.example](.env.example)); every one has a safe default.

| Variable | Default | Purpose |
|---|---|---|
| `AI_PROVIDER` | `offline` | `offline`, `gemini`, `groq` or `ollama` |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | empty / `gemini-3.5-flash-lite` | Free key from Google AI Studio |
| `GROQ_API_KEY` / `GROQ_MODEL` | empty / `llama-3.3-70b-versatile` | Free key from console.groq.com |
| `OLLAMA_URL` / `OLLAMA_MODEL` | `http://localhost:11434` / `llama3.2` | Local model, no key needed |
| `BUSINESS_NAME`, `BUSINESS_OFFER`, `SENDER_NAME`, `SENDER_EMAIL` | demo values | Who the messages are from and what you sell |
| `TARGET_INDUSTRIES`, `IDEAL_MIN_EMPLOYEES`, `IDEAL_MAX_EMPLOYEES` | see file | Your ideal customer profile, used by scoring |
| `FOLLOWUP_DAYS` | `3` | Days after a send before the follow-up is due |
| `LEAD_STATUSES` | `new,contacted,replied,qualified,won,lost,unsubscribed` | Lead statuses in display order. Add your own; the 7 defaults are used by the app and always stay |
| `DAILY_SEND_LIMIT` | `50` | Most messages that may go out per day (0 = none) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS` | empty | Enables "Send by email" for approved messages |
| `APP_USERNAME`, `APP_PASSWORD` | empty | Turns on a login prompt |
| `DATABASE_URL` | `sqlite:///data/leads.db` | Any SQLAlchemy URL |
| `MAX_UPLOAD_MB` | `5` | CSV upload limit |

If Gemini is busy (HTTP 503), the app waits and tries again, 3 tries in total. If the AI provider
still fails (busy, no key, rate limit, network), the app falls back to the offline template and shows a warning on the draft, so the workflow never breaks.

## Tests

```bash
python -m pytest -v
```

57 tests cover normalisation, duplicate rules, scoring, CSV import, the AI fact check,
Gemini retry and fallback, the approval rules, configurable statuses, the daily sending limit, unsubscribe handling, CSV-injection escaping, login, and full
click-through workflows over HTTP. Results: [docs/TESTING.md](docs/TESTING.md).

## Project structure

```
app/
  main.py              FastAPI app, security middleware, router registration
  config.py            settings from .env
  database.py          engine, session, table creation
  models.py            Lead, Message, Activity, FollowUp, Suppression
  services/            business logic (no HTTP here)
    normalize.py       cleaning, validation, keys for matching
    dedupe.py          duplicate rules and scan
    scoring.py         transparent scoring rules
    leads.py           create/update/merge/status/unsubscribe/follow-ups + activity log
    csv_import.py      preview and commit
    ai.py              providers, prompts, offline templates, fact check
    outreach.py        approval state machine, SMTP, .eml/CSV export
    stats.py           dashboard numbers
  routers/             HTTP routes (HTML pages + /api)
  templates/, static/  UI
data/                  sample CSVs (synthetic); the database is created here
scripts/               sample data generator, demo seeder
tests/                 pytest suite
docs/                  technical documentation, testing evidence, demo script, screenshots
```

## Documentation

- [Technical documentation](docs/TECHNICAL_DOCUMENTATION.md): problem, solution, architecture, data flow, decisions, security, limitations, future work
- [Testing evidence](docs/TESTING.md)
- [Demo video script](docs/DEMO_SCRIPT.md)
- [Progress log](PROGRESS_LOG.md)

## Data sources and attribution

- **All lead data is synthetic.** `scripts/generate_sample_data.py` creates fictional people
  and companies with a fixed seed. Every email and website uses the reserved `.example`
  domain (RFC 2606), so no real person, company or inbox is used. Some names come from the
  [Faker](https://github.com/joke2k/faker) library (MIT licence).
- Open-source libraries: FastAPI (MIT), Starlette (BSD-3), Uvicorn (BSD-3), SQLAlchemy (MIT),
  Jinja2 (BSD-3), RapidFuzz (MIT), HTTPX (BSD-3), python-dotenv (BSD-3), python-multipart (Apache-2.0), pytest (MIT).
- Optional AI services: Google Gemini API and GroqCloud free tiers, or Ollama (MIT) locally.
- Development assistance: code was drafted with an AI coding assistant (Claude Code). The
  design decisions, testing and review are documented in the progress log.

## Responsible use

LeadFlow never sends anything without a human approving it, honours unsubscribe requests
permanently (the email stays suppressed even if the lead is deleted), and adds an opt-out
line and a `List-Unsubscribe` header to emails. Before contacting real people, make sure you
have a lawful basis to do so under the rules that apply to you (e.g. GDPR/PECR, CAN-SPAM,
Pakistan's PECA).
