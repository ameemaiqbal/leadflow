# Progress Log: P01 Smart Lead Management & Outreach (LeadFlow)

| Field | Detail |
|---|---|
| Intern | Ameema Iqbal (DGH2600172), AI Automation Engineer |
| Project | P01, Smart Lead Management & Outreach |
| Assigned | Mon 21 Dec 2026, 9:26 AM (Google Classroom) |
| Due | Sun 27 Dec 2026, 11:59 PM |
| Repository | `leadflow/` |

## How this log was written (please read first)

This log is meant to be an honest record, as the handbook asks ("Honest claims, state
limitations").

- **Part A** records the first build on 21 Dec 2026. That build was done with an AI coding
  assistant (Claude Code). Part A lists what really happened during that build: the plan,
  decisions, every problem that came up and how it was fixed. Nothing in Part A is written as
  if I typed the code myself.
- **Part A2** records code changes made with the AI assistant after the first build.
- **Part B onwards** is written by me (Ameema), in my own words, as I learn the code, run it,
  test it, change it, push it and record the demo. Every problem I face there is my own.

---

# Part A: First build with an AI coding assistant (21 Dec 2026)

## A1. Understanding the brief

- Read the brief in Classroom. Noted the due date is **27 Dec**, two days earlier than the
  handbook's schedule (23-29 Dec), and that the submission needs a **ZIP and a demo video** in
  addition to the GitHub repo.
- Listed the 8 required features and mapped each one to a screen before building (see README
  "Features" table).
- Rules that shaped the design: never send without human approval, don't invent facts in AI
  messages, respect unsubscribe, no secrets in GitHub, synthetic data only, free tools only.

## A2. Approaches considered and the decision

| Option | Pros | Cons | Decision |
|---|---|---|---|
| Streamlit | very fast UI | multi-step flows (preview → commit, approve → send) and an API are awkward | rejected |
| React/Next.js + FastAPI | best UI | two projects + build step, more to explain in 7 days | rejected |
| n8n / Zapier only | good automation | brief asks for *one application* with its own database and UI | kept as future work |
| **FastAPI + SQLite + Jinja2 pages** | one process, no frontend build, easy to run for a reviewer, easy to test | UI is simpler than a JS app | **chosen** |

Other decisions and why:

| Decision | Why |
|---|---|
| Scoring by transparent rules, not by an LLM | Brief asks for "clear reasoning"; rules are repeatable, free, testable, and every point can be shown |
| AI provider pluggable (Gemini / Groq free tiers, Ollama, offline templates) | No paid tool needed; demo can't break if a key is missing or rate-limited |
| AI gets only the stored lead fields, never email/phone; output is fact-checked | Brief: "do not invent company or prospect information"; privacy |
| Approval rules enforced in the service layer, not only in the buttons | A hand-made POST request must not be able to send an unapproved message |
| Two duplicate levels: exact (blocked) and likely (user confirms) | Fuzzy matches can be wrong, so a human decides those |
| Export first (.eml, mail app, CSV), SMTP optional | Brief allows a draft/export system; SMTP needs real credentials |
| Synthetic data with `.example` domains (RFC 2606) | No real person or inbox is ever used |

## A3. Changes from the original plan

1. **HTMX dropped.** The first plan said "Jinja2 templates + HTMX". While building, every
   screen worked fine as normal HTML forms with POST → redirect → GET, so HTMX was not added.
   Reason: one less library, no CDN, and less code to explain. Only a tiny script for
   "Are you sure?" confirmations remains.
2. **Lead merge and a "Find duplicates" page added.** The plan only had duplicate detection on
   add/import. But the add form lets a user save a "likely duplicate" anyway, so there had to
   be a way to clean those up later.
3. **JSON API added** (`/api/leads`, `/api/stats`, Swagger at `/docs`) so tools like n8n could
   push leads in. Small extra, not in the brief.

## A4. Build order

1. Settings from `.env` with safe defaults (`config.py`), database setup (`database.py`).
2. Five tables: Lead, Message, Activity, FollowUp, Suppression (`models.py`).
3. Services: normalisation → duplicate rules → scoring → lead actions → CSV import → AI →
   approval/sending → dashboard stats.
4. Routers (pages + API), then templates and CSS.
5. Sample data generator and demo seeder.
6. Smoke run of the whole flow, then 44 automated tests, then screenshots of every page.
7. README, technical documentation, testing evidence, demo script, this log.

## A5. Problems faced and how they were solved

Each item: what went wrong, how it was found, the fix, and how the fix was checked.

**1. Which free AI models are available right now?**
- Problem: model names and free-tier limits change often; a hard-coded model could stop working.
- Found: before writing the AI code.
- Fix: checked the current Gemini and Groq free-tier documentation, used `gemini-2.5-flash`
  and `llama-3.3-70b-versatile` as defaults, but made the provider **and** model names `.env`
  settings, and added an offline fallback.
- Status: the live calls are **not tested yet** (no API key was available). Only the code path
  is tested with a mocked response. See Part B.

**2. Every offline draft showed a false "invented number" warning.**
- Problem: the fact check flags any number not found in the lead's data. The template says
  "a 15-minute call", and 15 is not in the data, so every draft got a warning.
- Found: while writing the fact check, reading it against the template text.
- Fix: the check now removes meeting lengths ("15-minute", "30 min") before looking for numbers.
- Checked by: `test_grounding_check_flags_invented_claims` asserts "15" is not flagged but "45%" is.

**3. The company's own email domain was flagged as an unknown link.**
- Problem: the sender email (`sales@automateco.example`) contains a domain that the link
  checker treated as an invented website.
- Fix: the sender email is added to the "known" text the check compares against.

**4. Same helper used across modules from a "private" function.**
- Problem: the leads router imported `_safe_cell` (underscore = private) from `outreach.py`
  to escape CSV cells, and `import json` was written inside functions.
- Fix: moved the helper to `normalize.py` as `safe_csv_cell`, moved imports to the top of the
  file, and replaced an old-style `db.query(...).count()` loop with one grouped SQL count.
- Why it matters: code quality is 20% of the score; shared helpers should live in one place.

**5. Spelling variants were not caught as duplicates (test failure).**
- Problem: "Aisha Khan" and "Ayesha Khan" at the same company were saved as two leads.
- Found: `test_add_lead_blocks_exact_and_confirms_likely_duplicates` failed (expected 409,
  got 200). 1 of 44 tests failed.
- Investigation: printed the similarity score: 85.7. The name threshold was 88.
- Fix: lowered `NAME_THRESHOLD` to 85. Kept the test that two *different* people at the same
  company (e.g. "Ali Raza" vs "Hira Malik") are still **not** flagged, so the lower threshold
  doesn't create false duplicates.
- Checked by: re-ran the failing test, then the full suite (44 passed).

**6. Activity history said "Message #None".**
- Problem: "Message #None → approved" appeared in the lead's history.
- Found: by looking at the lead page screenshot after seeding demo data.
- Cause: the message was written to the log before the database had given it an id.
- Fix: `db.flush()` right after creating the message, so it has an id before logging.

**7. Unsubscribed lead showed a high score.**
- Problem: an unsubscribed lead showed score 88 with priority "Low", and sat near the top of
  the list sorted by score. Confusing for a user.
- Found: leads list screenshot.
- Fix: unsubscribed leads now get score 0, with the reason "Unsubscribed: must not be
  contacted, score set to 0" shown. "Lost" leads keep their score but are Low priority.
- Checked by: `test_unsubscribed_is_never_prioritised` now asserts score 0.

**8. Too many "High priority" leads.**
- Problem: with High at ≥ 65, 24 of the 60 sample leads were High. A priority that covers 40%
  of leads doesn't help anyone choose.
- Fix: High raised to ≥ 70 (Medium 40-69). After the change: 20 High, 36 Medium, 4 Low.
- Limitation: the cut-offs are a judgement on synthetic data, not learned from real outcomes.

**9. Long email addresses overflowed the details card.**
- Found: lead page screenshot. Fix: `overflow-wrap: anywhere` on the details list.

**10. Sample data problems.**
- Company names like "Green Green Capital" appeared: two words were picked *with*
  replacement. Fix: `rng.sample` picks two different words.
- The deliberate phone duplicate used exactly the same phone text, so it didn't prove that
  "+92 300 1234567" and "+923001234567" match. Fix: the duplicate row now writes the number
  without spaces.
- The generator's first version gave one "same person, personal email" case a `@gmail.com`
  address. Even with a fake name, that could be a real person's inbox. Changed to
  `@personalmail.example` before any data was generated.
- The demo script named specific sample people, but those change if the data is regenerated.
  Fix: the script now describes the cases instead of names.

**11. Copying the project: `rsync` not installed.**
- Problem: the copy command failed (`rsync: command not found`).
- Fix: used `git archive` instead, which also guarantees that only tracked files (no `.env`,
  no database, no `.venv`) go into the copy and the ZIP.
- Checked by: unzipped the ZIP into an empty folder, installed from `requirements.txt` and ran
  the tests there: 44 passed.

**12. Documentation said 45 tests, the suite has 44.** Fixed in README.

## A6. Testing done in Part A

- Smoke run through the whole flow: import → analyse → draft → blocked export before approval
  → approve → .eml → mark sent → follow-up.
- 44 automated tests (details in `docs/TESTING.md`).
- Screenshots of dashboard, leads list, lead page, message review, import preview, follow-ups
  (`docs/screenshots/`).

## A7. Known limitations at the end of Part A

- Live Gemini / Groq / Ollama calls not tested; real SMTP sending not tested.
- Single user, no roles, no CSRF tokens.
- Fuzzy duplicate check compares against every lead (fine for thousands, slow for millions).
- The fact check is a heuristic; a wrong sentence without numbers or listed keywords can pass.
- Replies are logged by hand; no inbox integration.
- No database migrations.
- A warning from the test client ("install httpx2") is not fixed yet; it doesn't affect results.

---

# Part A2: Later changes with the AI coding assistant

## Day 2 · Tue 22 Dec 2026: retry when Gemini is busy

I asked for this change; Claude Code wrote the code, the tests and this entry.

- **Problem:** draft #37 (21 Dec) and draft #39 (22 Dec) both got Gemini HTTP 503, "This model is
  currently experiencing high demand". The app called Gemini only once, so one busy moment was
  enough to end up with the offline template.
- **Fix:** `_call_gemini` in `app/services/ai.py` now tries 3 times in total and waits 2 seconds,
  then 4 seconds. If the third try is also 503, the offline template is used as before, and the
  warning says "try 3 of 3".
- **Why only 503:** Google's troubleshooting guide says 503 is temporary and should be retried
  with growing waits. 400 and 404 are mistakes in the request, so a retry gives the same error.
  The guide also allows retrying 429 (rate limit), but we left it out: a used-up quota usually
  does not come back within a few seconds.
- **Considered:** the official Google SDK retries by itself, but it is a new dependency for
  something a short loop can do.
- **Default model:** `gemini-2.5-flash` (404 for new users, see Part B Problem 3) replaced by
  `gemini-3.5-flash-lite` in `.env.example`, `app/config.py` and the README.
- **Checked by:** 5 new test cases, full suite 49 passed. One manual run against a local fake server
  that answered 503, 503, 200: 3 calls, 6.1 seconds, reply accepted.
- **Not checked yet:** the retry on my laptop with the real Gemini API.
- **Limitation:** the page waits up to 6 seconds longer per draft while Gemini is busy, and a
  long outage still ends in the template.

## Day 2 · Tue 22 Dec 2026: "=" signs in the downloaded email

I found this bug by downloading a .eml and opening it in Outlook. Claude Code found the cause and
wrote the fix, the test and this entry.

- **Problem:** the email looked right in LeadFlow, but in Outlook some letters were replaced by
  "=": "reque=t", "data=entry", "s=ctor", "efficie=cy", "cont=ct".
- **Cause:** the email format wraps long lines at about 76 characters and marks each wrap with "="
  at the line end. The mail program should remove the "=" and join the lines. The email standard
  uses CRLF (`\r\n`) line endings, but our file had only LF (`\n`). It looks like Outlook skips two
  characters after "=", so with LF it also swallowed the first letter of the next line.
- **How the cause was confirmed:** a small script applied that rule to the same email text. The LF
  version broke in exactly the same 5 places as the Outlook window; the CRLF version had no errors.
- **Fix:** `export_eml` in `app/services/outreach.py` now uses
  `build_email(msg).as_bytes(policy=SMTP)`, Python's built-in setting for CRLF line endings.
- **Not affected:** sending by SMTP (Python's `smtplib` already uses CRLF), "Open in mail app"
  and CSV export.
- **Checked by:** 1 new test, which fails on the old code; full suite 50 passed.
- **Confirmed in Outlook (22 Dec, 5:42 PM):** I installed the fix on my laptop, downloaded message
  #39 as a new .eml and opened it in Outlook. All words are complete and there are no "=" signs.

## Day 6 · Sat 26 Dec 2026: configurable statuses and a daily sending limit

After the demo video was recorded, Claude compared the app with the project brief (about 9:35 PM)
and found two gaps. I chose to fix them; Claude Code wrote the code, the tests and this entry.

- **Gap 1 (brief section 5, "configurable statuses"):** the lead statuses were fixed in
  `app/models.py`.
- **Fix:** `LEAD_STATUSES` in `.env` sets the order and adds new ones, e.g. `meeting`. The 7
  original statuses always stay, because scoring, the dashboard and unsubscribe use them.
- **Gap 2 (brief section 9, "sensible sending limits"):** there was no limit.
- **Fix:** `DAILY_SEND_LIMIT` in `.env`, default 50. When it is reached, SMTP, .eml and CSV export
  are refused until the next day.
- **Decision:** "I sent it, mark as sent" is not blocked. That email has already gone out, so
  refusing to record it would make the history wrong.
- **Considered:** a settings page for statuses. Not done: more code, and the screens would no longer
  match the video.
- **Bug avoided:** if a status is removed from `.env` while a lead still has it, the lead page would
  have selected "new" by default and the dashboard would have left the lead out. Both now keep it.
- **Checked by:** 7 new tests, 57 passed (Linux, run by Claude). With default settings, 78 pages and
  API responses have the same content as before, so the video still matches the app.
- **Checked on my own laptop (26 Dec, about 9:48 PM):** I installed the update and ran the tests:
  57 passed, 1 warning in 32.31s.
- **Limitations:** the limit counts messages marked as sent, not files that were only downloaded.
  My own statuses add no score points and are not counted in the reply rate.

---

# Part B: My own work (Ameema)

One entry for each day I worked on the project. Where my own words are quoted, an English
translation is given and marked as a translation.

### Day 1 · Mon 21 Dec 2026

Worked on: setting up LeadFlow on my own laptop, running it for the first time, exploring the
dashboard, and connecting a free Gemini API key.

- Checked my Python version: 3.12.6 was already installed.
- Opened cmd in the project folder and ran `dir` to confirm the files were there.
- Created a virtual environment with `python -m venv .venv` and activated it.
- Ran `pip install -r requirements.txt`. It installed fine. pip showed a notice to upgrade pip
  itself; I ignored it because it doesn't affect the project.
- Made my settings file with `copy .env.example .env`.
- Ran `scripts\seed_demo.py`. Output: "Imported 60 leads (2 duplicates skipped, 2 invalid)".
  I learned those duplicate and invalid rows are in the sample data on purpose, to show that
  the import catches them.
- Started the app with uvicorn and opened the dashboard at `http://127.0.0.1:8000`.
- Explored the dashboard and learned: priority 70-100 = High, 40-69 = Medium, 0-39 = Low; the
  score is rule-based (fixed rules with reasons), not decided by AI; unsubscribed leads go on a
  suppression list and must not be contacted, unlike normal leads.
- Learned that warnings belong to each draft (fact check problem or AI provider failure). They
  have nothing to do with the lead's priority.
- Rejected the old template drafts (for example #28, Maurice George). Rejected messages stay in
  the history, they are not deleted.

Time spent: about 3.5 hours (7:30 PM to 11 PM)

**Problem 1:** My C: drive had no free space for the project.

What I tried: looked for another drive with free space.

Solution: extracted the project ZIP to `D:\Ameema\DigiHust_internship\Project 01\Projects`
instead. The project does not need to be on C:, it runs from any folder.

How I checked: ran `dir` in the new folder, then the install and the app worked from there.

What I learned: the project and its `.venv` can live on any drive.

**Problem 2:** I could not find where to get a Gemini API key.

What I tried: first I opened gemini.google.com by mistake (that is the chat app, it has no API
key).

Solution: the API key comes from `aistudio.google.com/apikey`. I created a key there and put it
in my `.env` file: `AI_PROVIDER=gemini` and `GEMINI_API_KEY=...`. I have not shared the key
with anyone and `.env` is not pushed to GitHub.

How I checked: after Problem 3 was fixed, drafts were generated by Gemini.

What I learned: the Gemini chat website and the Gemini API are different things.

**Problem 3:** Drafts showed "1 warning(s)" and were made by "offline-template" instead of
Gemini. Error: Gemini HTTP 404, "models/gemini-2.5-flash is no longer available to new users".

What I tried: opened the warning on the draft to see why Gemini was not used.

Solution: set `GEMINI_MODEL=gemini-3.5-flash-lite` in my `.env`. The old default model is not
given to new accounts any more, so the app could not use it and fell back to the template.
This is only fixed in my own `.env`. The default in `.env.example` and in `app/config.py`
(line 60) still needs updating, so a fresh clone doesn't hit the same 404.

How I checked: restarted the app and generated drafts for the top 5 leads. They were made by
gemini-3.5-flash-lite and the checks showed "ok".

What I learned: free model names change, so the model should be a setting, not hard-coded.

**Problem 4:** New draft #37 (Jennifer Martin) got Gemini HTTP 503, "model experiencing high
demand". The app fell back to the offline template.

What I tried: read the error message on the draft.

Solution: not fixed yet. The cause is load on Google's free-tier servers, so it is temporary
and not a bug in our code. Plan: reject this draft and retry later. I also need to add this to
the limitations in the docs (the free Gemini tier can be busy and return 503).

How I checked: pending, I will check after the retry.

What I learned: the offline fallback is useful, because the app keeps working even when the
AI service is busy.

### Day 2 · Tue 22 Dec 2026

Worked on: practising the full flow of the app (add lead, draft, approve, export, follow-up,
import), and starting to read the code.

- Restarted the app and added a lead by hand (Bilal Qureshi, synthetic). It got score 77, High.
- Rejected draft #39 (the template draft from the 503 error, see Problem 1).
- Approved draft #40, downloaded it as .eml and marked it sent, as practice only. No real email
  went out. The lead's status became "contacted" and a follow-up was set for 25 Dec.
- Imported `sample_leads_batch2.csv`. The lead count went from 61 to 73, which matches the 12
  new leads expected from that file. Then used "Re-score all".
- In the follow-up practice step, Mahnoor Farooq's follow-up moved from overdue (20 Dec) to
  upcoming (25 Dec).
- Tried changing `FOLLOWUP_DAYS` to 5 in my `.env` to see how the follow-up setting works.
- Started reading `app/config.py`. Next I will finish it, then `database.py` and `models.py`.

Time spent: 4.5 hours

**Problem 1:** Draft #39 (for Bilal Qureshi) fell back to the offline template because Gemini
returned HTTP 503 again (model busy), the same as draft #37 on Day 1.

What I tried: asked for the app to retry when Gemini is busy, instead of giving up after one try.

Solution: auto-retry on 503 was added with the AI coding assistant (details in Part A2, "retry
when Gemini is busy"). I installed the update on my laptop.

How I checked: the next draft, #40, was made by gemini-3.5-flash-lite. I don't know if a retry
was actually needed for it, so the retry itself is still not proven with the real API.

What I learned: a 503 is temporary, so waiting a little and trying again is the right fix.

**Problem 2:** When I opened the downloaded .eml in Outlook, some letters were replaced by "="
("reque=t", "data=entry", "s=ctor", "efficie=cy", "cont=ct"). In LeadFlow the same email looked
normal.

What I tried: compared the email in the app with the one in Outlook and reported it.

Solution: the .eml file had LF line endings, but email needs CRLF. Fixed with the AI coding
assistant (details in Part A2, '"=" signs in the downloaded email').

How I checked: installed the fix and opened a new .eml in Outlook at 5:42 PM. All words were
complete, no "=" signs.

What I learned: a file can look fine in our app and still break in another program, so exports
must be tested in the real program (Outlook).

**Problem 3:** While reading `config.py` I answered a question wrong. I thought removing
`GEMINI_MODEL` from `.env` would make the app run offline.

What I tried: reasoned from the setting name.

Solution: when `GEMINI_MODEL` is missing, the app uses the default model written in
`config.py`. The setting that defaults to offline is `AI_PROVIDER`.

How I checked: it was explained to me afterwards, using the defaults in `config.py`.

What I learned: every setting in `config.py` has its own default; `AI_PROVIDER` chooses the
provider, `GEMINI_MODEL` only chooses which Gemini model.

### Day 3 · Wed 23 Dec 2026

Worked on: reading the code file by file, with question-and-answer checks after each file. I did
not change any code today.

- `config.py`: the settings that come from `.env`, and the default used when one is missing.
- `database.py`: how the app connects to the SQLite database.
- `models.py`: the tables, the difference between a row's own `id` and `lead_id`, and how a
  follow-up's state is stored.
- `normalize.py` and `dedupe.py`: how emails, phones and websites are cleaned before comparing,
  and the three duplicate results: exact, likely and none.
- `scoring.py`: how points are added, how the total becomes High / Medium / Low, and why the
  score uses rules and not AI.

  My answer to "Why is scoring done with rules and not AI?", in my own words:

  > Rules sy same lead ka score hamesha same aata hai or same bhi aata hai lekin agar yay kaam AI karay tu accuracy mai farq aye ga or kharcha bhi hoga

  English translation: "With rules, the same lead always gets the same score. If AI did this work, the accuracy would change and it would also cost money."

- `ai.py`: which lead facts are sent to the AI, the rules in the prompt, the fact check
  (grounding check), the 503 retry and the offline fallback.
- `outreach.py`: the approval rules before a message can be exported or sent.

Time spent: 5:30 PM to 8:30 PM

**Problem 1:** I thought that if `FOLLOWUP_DAYS` is missing from `.env`, the app asks the user
for it.

What I tried: answered from what I expected the app to do.

Solution: the app never asks. `config.py` uses the default, 3 days.

How I checked: it was explained to me with the `FOLLOWUP_DAYS` line in `config.py`, which has 3
as its default.

What I learned: every setting in `config.py` falls back to a default; the user is not asked.

**Problem 2:** I was not clear how two messages of the same lead are linked.

What I tried: answered the question about two messages for one lead.

Solution: each message gets its own `id`, but both have the same `lead_id`, which points to the
lead they belong to.

How I checked: on the retry question I answered correctly: a new message gets a new id (for
example 41) but the same `lead_id`.

What I learned: `id` names the row itself, `lead_id` links it to another table.

**Problem 3:** I got two duplicate cases wrong: the same phone number written in different
formats, and a similar name with the same website.

What I tried: answered from how the values look on screen.

Solution: phone numbers are cleaned first, so the same phone in different formats is an
**exact** duplicate. A similar name plus the same website is a **likely** duplicate, which the
user must confirm.

How I checked: on the retry questions I answered all three correctly: same email = exact (the
app does not save it), similar name + same website = likely, nothing important similar = none.

What I learned: the app compares cleaned values, not what the user typed.

**Problem 4:** In a scoring question I did not add the points for "replied".

What I tried: worked out the score and priority myself.

Solution: status "replied" adds 10 points, so a lead with 38 points becomes 48, which is Medium,
not Low.

How I checked: it was explained to me with the "replied" rule (10 points) in `scoring.py`.

What I learned: I must go through every rule in the list, not only the big ones.

**Problem 5:** I knew that editing an approved message turns it back into a draft, but I thought
I could then send it again straight away.

What I tried: answered from what I remembered of the approval flow.

Solution: the edited draft must be approved again before it can be sent. This rule is in `outreach.py`, not only on the buttons.

How I checked: it was explained to me with the approval rules in `outreach.py`.

What I learned: any change after approval needs a new human approval.

**RapidFuzz check (later that night, about 11 PM):** I ran this in my venv to see the name
similarity score that `dedupe.py` uses:

`python -c "from rapidfuzz import fuzz; print(fuzz.token_sort_ratio('sara ahmed', 'sarah ahmed'))"`

Result: `95.23809523809523`. That is above `NAME_THRESHOLD = 85` in `dedupe.py`, so "sara ahmed"
and "sarah ahmed" count as similar names.

**Not done today:** I did not run the tests myself. Next (24 Dec): run the tests on my own laptop
and write my Part B notes in my own words. GitHub and the demo video come after that.

### Day 4 · Thu 24 Dec 2026

Worked on: running the automated tests on my own laptop for the first time (about 9:30 PM,
after university).

- Ran `python -m pytest -v` in my venv.
- Result: **50 passed, 1 warning in 24.35s**. Screenshot saved in
  `docs/screenshots/tests-intern-laptop-24-dec.png` and added to `docs/TESTING.md`.
- The 1 warning is a `StarletteDeprecationWarning` from `fastapi/testclient.py` about `httpx`.
  It comes from a library, it is not a failing test.

Time spent: about 25 minutes (estimate from chat times, about 9:25 PM to 9:48 PM)

**Problem 1:** My first try to activate the venv did not work.

What I tried: ran the activate command from the window I had open.

Solution: the window was in `Project 01`, but the project and its `.venv` are in
`Project 01\Projects`. I moved into the right folder and activated the venv there.

How I checked: the prompt showed `(.venv)` and the tests ran.

What I learned: commands like `.venv\Scripts\activate` only work from the folder that
contains `.venv`.

**My own notes for today** (answers to three review questions, in my own words):

1. What was hardest so far, and how did I come to understand it?

   > python ke files mai coding ka structure thora mushkil laga

   English translation: "The structure of the code in the Python files felt a bit difficult."

   > Python files ka structure ab samajh aa gaya hai or code ky important parts samjhny sy or app ko khud explore krny sy kafi cheezein clear hogyin

   English translation: "I understand the structure of the Python files now. Understanding the important parts of the code and exploring the app myself made many things clear."

2. Why must a human approve a message before it is sent?

   > kiun ky AI ghalti kr skta hai or apnay pas sy cheezein add bhi kr skta or jo likhna zaroori ho wo bhi chor skta

   English translation: "Because AI can make mistakes, can add things on its own, and can also
   leave out things that must be written."

3. One limitation I would improve: email sending. Right now an approved message is downloaded
   and sent by hand; sending straight from the app has not been tested on a real account. (This
   is not required by the brief: a draft/export system is accepted when email integration is not
   available.) When asked what is hard about sending by hand, for example with 50 leads:

   > time taking hota yay

   English translation: "It takes a lot of time."

   > future enhancements mai esse py kaam krna chahun gi

   English translation: "I would like to work on this in future enhancements."

**Next:** 25 Dec GitHub, 26 Dec demo video, 27 Dec final check and submission.

### Day 5 · Fri 25 Dec 2026

Worked on: putting the project on GitHub, in the browser, with step-by-step guidance from the AI
assistant.

- Created the public repo https://github.com/ameemaiqbal/leadflow.
- Uploaded the files from the extracted submission ZIP, not my laptop working folder, because
  the working folder has my real `.env` with the API key. First commit: `0b760d8` "Add LeadFlow
  P01" (7:32 PM).
- Checks done by the AI assistant on a fresh clone of my repo: all 62 files match the
  submission ZIP, there is no `.env` in any commit, and no Gemini key pattern was found. The 50
  tests passed on a clone taken before the two dotfiles below were added (Linux).
- The submission ZIP was also checked against handbook section 8: all 11 required repo items
  are there. Still open: Part C of this log is empty.
- README: the clone command now has my real repo URL instead of `<your-repo-url>`.
- Evening: made a test recording, then did a practice run of the demo without recording,
  until after midnight (continued on Day 6).
- Before starting the practice from an empty app, I backed up the old database: I checked the
  `data` folder first, then renamed `leads.db` to `leads-backup.db`.

Time spent: GitHub part about 6:40 PM to 7:50 PM, then test recording and practice until after
midnight (total for the evening not recorded)

**Problem 1:** On my first drag, the files landed outside GitHub's upload box, so Chrome opened
them as local tabs.

What I tried: dragging the files onto the repo page.

Solution: opened "uploading an existing file" and dropped the files inside the upload box.
Nothing had been uploaded by the first drag.

How I checked: GitHub showed the files in the upload list, and after the commit they were in
the repo.

What I learned: files must be dropped inside the upload box, not anywhere on the page.

**Problem 2:** After the upload only 60 of 62 files were in the repo. `.gitignore` and
`.env.example` were missing; both names start with a dot.

What I tried: compared the repo with the ZIP to find which files were missing.

Solution: created both files through GitHub's "new file" page: commits `727111a` (7:46 PM) and
`d041f7d` (7:49 PM).

How I checked: the fresh clone has all 62 files, matching the ZIP.

What I learned: files whose names start with a dot can be skipped by the browser upload, so
the file count must be checked after uploading.

**My own notes for today** (in my own words):

> github py project uplaod krna

English translation: "Uploading the project to GitHub."

**Next:** finish practice and record the demo video; 27 Dec Part C, final ZIP and submission.

### Day 6 · Sat 26 Dec 2026

Worked on: finishing the demo practice and recording the demo video.

- Practice run continued after midnight from Day 5 (see Problem 1).
- 7:04 PM: practice finished.
- 8:46 PM: demo video recorded, 1.47 GB.
- The file was too big to upload in the chat, so I uploaded it to Google Drive (link shared at
  9:19 PM): https://drive.google.com/file/d/1DisZG6xi6ByT8ozOWh4FKrMv8YET1Maa/view?usp=sharing
- Added the video link to `README.md` ("Demo video" section).
- Not checked yet: whether the Drive link opens for someone who is not signed in to my account.
- Video length: 21 min 19 s.
- After the video: chose to fix two gaps that Claude found by comparing the app with the brief
  (configurable statuses, daily sending limit). Details in Part A2. The video does not show them.
- About 9:48 PM: installed that update on my laptop and ran `python -m pytest -v`: **57 passed,
  1 warning in 32.31s**. Screenshot: `docs/screenshots/tests-intern-laptop-26-dec.png`.

Time spent: about 2 hours 20 minutes (estimate from chat times, about 7:04 PM to 9:23 PM)

**Problem 1:** In the practice run (about 12:16 AM), a repeated lead (Sana Khan) was not caught as
a duplicate.

What I tried: not recorded.

Solution: not confirmed. The likely cause is in the practice scripts I was given, not in the
app: the two scripts used different emails for the same person (for Ayesha,
`ayesha@testlogistics.example` and `ayesha.malik@testlogistics.example`), so the entries did not
match by email. This was not shown to be an app bug.

How I checked: not checked yet.

What I learned: not recorded; the cause still needs to be confirmed.

**My own notes for today** (in my own words):

> Video banate huay kuch mushkil nhi laga

English translation: "Nothing was difficult while making the video."

**Next:** 27 Dec final check and submission.

---

# Part C: Final summary

**What works** (in my own words):

> App mein sb theek chal raha hai

English translation: "Everything in the app is working fine."

Known limitations, which still apply (full list in `docs/TECHNICAL_DOCUMENTATION.md`, section 11):
- Sending straight from the app by SMTP has not been tested on a real account; approved
  messages are downloaded (.eml) and sent by hand.
- The Gemini 503 retry is tested with mocked replies and a local fake server, not yet proven
  against a real Google 503. Live Groq and Ollama calls are not tested.
- Single user, no roles, no CSRF protection: meant for localhost or behind the login.
- The fact check is a heuristic and can miss a false sentence.
- Replies are logged by hand; there is no inbox integration.
- The daily sending limit counts messages marked as sent, not files that were only downloaded.
- The Sana Khan practice case (Day 6) is not confirmed either way.

**What I changed myself after the first build** (in my own words):

> maine app build karwany ky bad gemini ka version change karwaya tha

English translation: "After having the app built, I had the Gemini version changed."

What was changed: on Day 1 I set `GEMINI_MODEL=gemini-3.5-flash-lite` in my own `.env` because
`gemini-2.5-flash` gave a 404 for new users (Part B, Day 1, Problem 3). On Day 2 the default
model in `.env.example`, `app/config.py` and the README was changed to the same model with the
AI coding assistant (Part A2, "retry when Gemini is busy"). The other later changes (503 retry,
.eml line endings, configurable statuses, daily sending limit) were also made with the AI coding assistant at my request, see Part A2.

**What I still can't explain well, and what I'm doing about it** (in my own words):

> aesa tu kuch nhi hai

English translation: "There is nothing like that."

**Final test result:** 26 Dec 2026, on my own laptop (Windows): `python -m pytest -v`, 57 passed,
1 warning (library deprecation warning, not a failure). The run on 24 Dec, before the last 7 tests
were added, gave 50 passed. Evidence in `docs/TESTING.md`.

**Submitted on:** _(not submitted yet)_
