# Demo video script (about 8-10 minutes)

Record the real app running locally. Start with an empty database so the import is live:

```bash
rm -f data/leads.db            # Windows: del data\leads.db
uvicorn app.main:app --reload
```

If you have a free Gemini or Groq key, set `AI_PROVIDER` in `.env` before recording so the
AI part is live; otherwise say clearly that offline mode is on.

| # | Time | Show | Say |
|---|---|---|---|
| 1 | 0:00 | Empty dashboard | The problem: leads in spreadsheets, duplicates, no priorities, forgotten follow-ups. LeadFlow covers capture → prioritise → draft → approve → send → follow up. |
| 2 | 0:45 | Architecture diagram in `docs/TECHNICAL_DOCUMENTATION.md` | FastAPI + SQLite + Jinja; routers only handle HTTP, all rules in `services/`; AI provider is pluggable with an offline fallback. Why each tool (free, no setup, explainable). |
| 3 | 1:45 | Import CSV → upload `data/sample_leads.csv` → preview | 60 new, 2 repeated inside the file (same email in capital letters; same phone written without spaces), 2 invalid (no contact details; broken email). Nothing saved yet. Import. |
| 4 | 2:30 | Import `data/sample_leads_batch2.csv` | 1 exact duplicate (same email with different case and spaces), 2 likely (a first-name spelling variant at the same company domain; the same person with a personal email and "Pvt Ltd" added to the company). Choose Merge for likely and show the merged lead's history. |
| 5 | 3:15 | Add lead → re-enter an existing email | Blocked. Then a similar name at the same company → asks for confirmation. Leads → Find duplicates. |
| 6 | 4:00 | Leads list: filter High + Logistics, sort by score | Categorise, filter, export CSV. |
| 7 | 4:30 | Open a top lead → Why this score → Generate summary | Every point has a reason; rules are configurable in `.env`. |
| 8 | 5:15 | Generate draft (friendly tone) | Show "Facts given to the AI". Explain the no-invention prompt and the fact check. Type "We helped 300 companies grow 40%" and save: warnings appear. Remove it. |
| 9 | 6:00 | Approve; then edit again | Editing an approved message sends it back to draft. Approve again. Show Hold and Reject on another draft. |
| 10 | 6:30 | Download .eml / Open in mail app / Export approved CSV → "I sent it" | No sending without approval. Lead becomes "contacted" and a follow-up appears 3 days later. |
| 11 | 7:15 | Follow-ups page → Draft follow-up → Log "Reply received" on the lead | Follow-up subject is "Re: …". Logging a reply closes the follow-up and moves the lead to replied. |
| 12 | 7:45 | Unsubscribe a lead | Drafts rejected, follow-ups cancelled, email suppressed; re-import of that email shows "do-not-contact". |
| 13 | 8:15 | Dashboard | Pipeline, approval queue, overdue, reply rate, recent activity. `/docs` for the API. |
| 14 | 8:45 | Terminal: `python -m pytest -v` | 57 tests passing (50 when the video was recorded). Security: secrets in `.env`, escaping, CSV-injection guard, upload limits, optional login. |
| 15 | 9:15 | Limitations + future work slide/README | Single user, heuristic fact check, no inbox sync, O(n) duplicate scan; next: IMAP replies, roles, Postgres, learned scoring. |
