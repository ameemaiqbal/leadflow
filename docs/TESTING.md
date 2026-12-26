# Testing evidence

## How to run

```bash
pip install -r requirements.txt
python -m pytest -v
```

Each test gets a fresh temporary SQLite database. AI runs in offline mode and SMTP is
disabled, so the suite needs no API key and makes no network calls.

## What is covered

| File | What it proves |
|---|---|
| `tests/test_dedupe.py` | phone/domain/company normalisation; exact email (any case) and phone (any format) matches; fuzzy matches on domain + name and company + name; different people at one company and same names on Gmail are **not** flagged; database scan of saved pairs |
| `tests/test_scoring.py` | ideal lead is High and the score equals the sum of the reasons shown; sparse lead is Low; unsubscribed is 0/Low; interest words raise the score |
| `tests/test_csv_import.py` | header aliases and full-name splitting; sample file gives 60 new, 2 in-file duplicates, 2 invalid; second batch finds 1 exact + 2 likely duplicates against saved leads; skip vs merge; suppressed emails refused; missing contact column rejected |
| `tests/test_ai.py` | offline draft uses only facts, has the opt-out line, no warnings, and email/phone are not sent to the AI; fact check flags invented %, funding/congrats, unknown links, placeholders, but not backed numbers or "15-minute"; provider failure falls back with a warning; Gemini 503 is retried (3 tries, waits 2s and 4s) and then falls back, while 400/404/429 are not retried; LLM JSON in code fences is parsed and checked |
| `tests/test_outreach.py` | unapproved messages can't be sent/exported (SMTP, manual, .eml, CSV); hold/reject/reopen paths; editing an approved message forces re-approval and is re-checked; sending moves lead to contacted and schedules a follow-up; sent messages are immutable; follow-up drafts reference the previous subject; unsubscribe blocks everything; CSV formula injection escaped; `.eml` has `List-Unsubscribe`, uses CRLF line endings and keeps long lines intact; the daily limit blocks SMTP, `.eml` and CSV, still lets a hand-sent message be recorded, and starts again the next day |
| `tests/test_web.py` | every page loads; add-lead blocks exact and confirms likely duplicates; validation errors shown; full click-through (import → analyse → draft → blocked export → approve → .eml → mark sent → follow-up → reply closes follow-ups); bulk drafting creates drafts only; non-CSV upload and path-traversal tokens refused; API returns 409 on duplicates; Basic login; HTML escaping; statuses are read from `.env` and the built-in ones always stay; a custom status works in the status form, filter/export and stats, and is not lost if removed from `.env`; the limit message replaces the send options |

## Latest result

Run on 26 Dec 2026 by the AI coding assistant, Python 3.13, Linux:

```
tests/test_ai.py::test_offline_draft_uses_only_facts_and_has_unsubscribe PASSED [  1%]
tests/test_ai.py::test_grounding_check_flags_invented_claims PASSED      [  3%]
tests/test_ai.py::test_provider_failure_falls_back_to_offline PASSED     [  5%]
tests/test_ai.py::test_llm_output_is_parsed_and_checked PASSED           [  7%]
tests/test_ai.py::test_offline_summary_mentions_score_and_reasons PASSED [  8%]
tests/test_ai.py::test_gemini_busy_is_retried_until_it_works PASSED      [ 10%]
tests/test_ai.py::test_gemini_still_busy_after_three_tries_uses_template PASSED [ 12%]
tests/test_ai.py::test_gemini_other_errors_are_not_retried[400] PASSED   [ 14%]
tests/test_ai.py::test_gemini_other_errors_are_not_retried[404] PASSED   [ 15%]
tests/test_ai.py::test_gemini_other_errors_are_not_retried[429] PASSED   [ 17%]
tests/test_csv_import.py::test_header_aliases PASSED                     [ 19%]
tests/test_csv_import.py::test_full_name_is_split PASSED                 [ 21%]
tests/test_csv_import.py::test_sample_file_preview_flags_problems PASSED [ 22%]
tests/test_csv_import.py::test_second_batch_detects_overlap_with_saved_leads PASSED [ 24%]
tests/test_csv_import.py::test_commit_skip_vs_merge PASSED               [ 26%]
tests/test_csv_import.py::test_suppressed_email_is_not_imported PASSED   [ 28%]
tests/test_csv_import.py::test_missing_contact_column_is_rejected PASSED [ 29%]
tests/test_dedupe.py::test_phone_normalization_ignores_format PASSED     [ 31%]
tests/test_dedupe.py::test_domain_prefers_website_and_ignores_free_mail PASSED [ 33%]
tests/test_dedupe.py::test_company_name_normalization PASSED             [ 35%]
tests/test_dedupe.py::test_exact_email_match_is_case_insensitive PASSED  [ 36%]
tests/test_dedupe.py::test_exact_phone_match PASSED                      [ 38%]
tests/test_dedupe.py::test_likely_match_same_domain_similar_name PASSED  [ 40%]
tests/test_dedupe.py::test_likely_match_similar_company_and_name PASSED  [ 42%]
tests/test_dedupe.py::test_different_people_same_company_are_not_duplicates PASSED [ 43%]
tests/test_dedupe.py::test_same_name_on_gmail_is_not_a_duplicate PASSED  [ 45%]
tests/test_dedupe.py::test_find_duplicates_against_database PASSED       [ 47%]
tests/test_dedupe.py::test_scan_existing_finds_saved_pairs PASSED        [ 49%]
tests/test_outreach.py::test_unapproved_message_cannot_be_sent_or_exported PASSED [ 50%]
tests/test_outreach.py::test_hold_and_reject_paths PASSED                [ 52%]
tests/test_outreach.py::test_editing_an_approved_message_requires_reapproval PASSED [ 54%]
tests/test_outreach.py::test_mark_sent_updates_lead_and_schedules_followup PASSED [ 56%]
tests/test_outreach.py::test_follow_up_draft_references_previous_message PASSED [ 57%]
tests/test_outreach.py::test_unsubscribed_lead_is_blocked_everywhere PASSED [ 59%]
tests/test_outreach.py::test_csv_export_escapes_formulas PASSED          [ 61%]
tests/test_outreach.py::test_eml_has_unsubscribe_header PASSED           [ 63%]
tests/test_outreach.py::test_eml_uses_crlf_so_outlook_reads_long_lines PASSED [ 64%]
tests/test_outreach.py::test_daily_limit_blocks_every_way_out PASSED     [ 66%]
tests/test_outreach.py::test_daily_limit_starts_again_the_next_day PASSED [ 68%]
tests/test_scoring.py::test_ideal_lead_scores_high_with_reasons PASSED   [ 70%]
tests/test_scoring.py::test_sparse_lead_scores_low PASSED                [ 71%]
tests/test_scoring.py::test_unsubscribed_is_never_prioritised PASSED     [ 73%]
tests/test_scoring.py::test_interest_words_in_notes_add_points PASSED    [ 75%]
tests/test_web.py::test_all_pages_load PASSED                            [ 77%]
tests/test_web.py::test_add_lead_blocks_exact_and_confirms_likely_duplicates PASSED [ 78%]
tests/test_web.py::test_validation_errors_are_shown PASSED               [ 80%]
tests/test_web.py::test_full_workflow PASSED                             [ 82%]
tests/test_web.py::test_bulk_generate_creates_drafts_only PASSED         [ 84%]
tests/test_web.py::test_import_rejects_non_csv_and_bad_tokens PASSED     [ 85%]
tests/test_web.py::test_api_rejects_duplicates PASSED                    [ 87%]
tests/test_web.py::test_basic_auth_when_configured PASSED                [ 89%]
tests/test_web.py::test_html_is_escaped PASSED                           [ 91%]
tests/test_web.py::test_statuses_come_from_env_and_built_in_ones_always_stay[-expected0] PASSED [ 92%]
tests/test_web.py::test_statuses_come_from_env_and_built_in_ones_always_stay[New, Contacted, Replied, Meeting, qualified, won, lost, unsubscribed, meeting-expected1] PASSED [ 94%]
tests/test_web.py::test_statuses_come_from_env_and_built_in_ones_always_stay[new, meeting-expected2] PASSED [ 96%]
tests/test_web.py::test_custom_status_works_and_is_not_lost_when_removed PASSED [ 98%]
tests/test_web.py::test_daily_limit_is_shown_instead_of_the_send_buttons PASSED [100%]
======================== 57 passed, 1 warning in 1.77s =========================
```

## Run on the intern's own laptop

Run by the intern on 24 Dec 2026 (about 9:30 PM), Windows, in the project's `.venv`, with
`python -m pytest -v`:

```
50 passed, 1 warning in 24.35s
```

The 1 warning is a `StarletteDeprecationWarning` from `fastapi/testclient.py` ("Using `httpx`
with `starlette.testclient` is deprecated; install `httpx2` instead"). It comes from a library,
not from a failing test, and does not change any result.

Screenshot: [tests-intern-laptop-24-dec.png](screenshots/tests-intern-laptop-24-dec.png)

Run again by the intern on 26 Dec 2026 (about 9:48 PM), after installing the statuses and sending
limit update (7 new tests), same laptop and command, with the same warning:

```
57 passed, 1 warning in 32.31s
```

Screenshot: [tests-intern-laptop-26-dec.png](screenshots/tests-intern-laptop-26-dec.png)

## Manual checks

Done by running the app with `scripts/seed_demo.py` data and opening each page in headless
Chrome. Screenshots are in [screenshots/](screenshots/).

| Check | Result |
|---|---|
| Dashboard shows totals, approval queue, overdue follow-up, bars, recent activity | OK ([dashboard.png](screenshots/dashboard.png)) |
| Import preview of `sample_leads_batch2.csv` after the first file: 12 new, 1 exact, 2 likely | OK ([import-preview.png](screenshots/import-preview.png)) |
| Lead page shows every scoring reason with points | OK ([lead-detail.png](screenshots/lead-detail.png)) |
| Message page shows edit box, decision buttons, export options and the facts given to the AI | OK ([message-review.png](screenshots/message-review.png)) |
| Follow-ups page groups overdue / upcoming | OK ([followups.png](screenshots/followups.png)) |
| 26 Dec, by the AI assistant: 78 pages and API responses compared before and after the statuses/limit change, same demo database, default settings | OK, same content |
| 26 Dec, by the AI assistant: app run with two extra statuses and a limit of 4 | OK, statuses shown on the dashboard and lead page, limit message shown on the message page |
| Downloaded `.eml` (message #39) opened in Outlook by the intern on 22 Dec 2026, after the line-ending fix | OK, complete words and no "=" signs |

Bugs found during these checks and fixed are listed in [../PROGRESS_LOG.md](../PROGRESS_LOG.md).

## Not yet tested

- Live calls to Groq / Ollama. Live Gemini drafts were generated on the intern's laptop on
  21 Dec 2026 (see PROGRESS_LOG.md, Part B).
- The Gemini retry against a real Google 503. It is tested with mocked replies, and once by hand
  against a local fake server (503, 503, 200: 3 calls, 6.1 seconds, reply accepted).
- Real SMTP delivery (needs a mailbox and App Password; the "not configured" and "not
  approved" refusals are tested).
