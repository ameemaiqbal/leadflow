"""AI features: lead summaries and outreach drafts.

Design rules
- The model only ever sees *verified facts*: the non-empty fields stored for the lead
  plus our own business description. Nothing is scraped or guessed.
- The prompt forbids inventing facts, and every draft is run through a grounding
  check that flags numbers, links, emails and "I saw your recent..." style claims
  that are not backed by the facts. Warnings are shown to the human reviewer.
- Providers are pluggable: gemini / groq (free tiers), ollama (local, free) or
  offline (templates, no network). If a provider fails, we fall back to offline
  so the app keeps working, and we say so in the draft's warnings.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

import httpx

from ..config import settings
from ..models import Lead, Message

UNSUBSCRIBE_LINE = (
    "If you'd rather not hear from us, just reply \"unsubscribe\" and we won't contact you again."
)
TONES = ["professional", "friendly", "short"]

# Gemini answers HTTP 503 when its servers are busy. That is usually temporary, so we try again.
GEMINI_MAX_TRIES = 3
GEMINI_RETRY_WAIT_SECONDS = 2  # wait 2s after the 1st try, 4s after the 2nd

FACT_FIELDS = {
    "first_name": "First name",
    "last_name": "Last name",
    "job_title": "Job title",
    "company": "Company",
    "industry": "Industry",
    "company_size": "Number of employees",
    "city": "City",
    "country": "Country",
    "website": "Company website",
    "source": "How we got this lead",
    "notes": "Our notes about this lead",
}


class AIError(RuntimeError):
    pass


@dataclass
class Draft:
    subject: str
    body: str
    generated_by: str
    facts: dict
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- facts

def build_facts(lead: Lead, previous: Message | None = None) -> dict:
    facts = {}
    for key, label in FACT_FIELDS.items():
        val = getattr(lead, key)
        if val not in (None, "", "other"):
            facts[label] = str(val)
    if previous is not None:
        facts["Our previous message subject"] = previous.subject
        if previous.sent_at:
            facts["Our previous message was sent on"] = previous.sent_at.strftime("%d %B %Y")
    return facts


def business_context() -> dict:
    return {
        "Our company": settings.business_name,
        "What we offer": settings.business_offer,
        "Sender name": settings.sender_name,
    }


# --------------------------------------------------------------------------- grounding check

NUMBER_RE = re.compile(r"\b\d[\d,.]*%?")
URL_RE = re.compile(r"\b(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|co|ai|pk|uk|example)\b[^\s]*", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
DURATION_RE = re.compile(r"\b\d{1,3}[- ]?(?:minute|min)s?\b", re.I)
RISKY_PHRASES = [
    "congratulations", "congrats", "i saw your", "i noticed your recent", "your recent post",
    "recently raised", "funding", "award", "your article", "your podcast", "we met", "mutual",
    "as we discussed", "following our call", "i read your",
]
PLACEHOLDER_RE = re.compile(r"\[[^\]]{2,30}\]|\{[^}]{2,30}\}|<[A-Z][^>]{1,30}>")


def grounding_check(text: str, facts: dict) -> list[str]:
    """Return warnings for claims in `text` that are not supported by `facts`."""
    source = " ".join(str(v) for v in {**facts, **business_context()}.values()).lower()
    source += " " + UNSUBSCRIBE_LINE.lower() + " " + settings.sender_email.lower()
    warnings = []
    # "a 15-minute call" is a meeting length, not a claim about the lead
    claims = DURATION_RE.sub("", text)
    for num in sorted(set(NUMBER_RE.findall(claims))):
        bare = num.rstrip(".,")
        if bare and bare not in source:
            warnings.append(f"Number '{bare}' does not appear in the lead's data. Check it is true.")
    for url in sorted(set(URL_RE.findall(text))):
        u = url.lower().rstrip(".,)")
        if "@" not in u and u.removeprefix("https://").removeprefix("http://").removeprefix("www.") not in source:
            warnings.append(f"Link '{u}' is not in the lead's data.")
    for mail in sorted(set(EMAIL_RE.findall(text))):
        if mail.lower() not in source:
            warnings.append(f"Email address '{mail}' is not in the lead's data.")
    low = text.lower()
    for phrase in RISKY_PHRASES:
        if phrase in low and phrase not in source:
            warnings.append(f"Mentions '{phrase}', which is not backed by the lead's data. Possible invented claim.")
    for ph in sorted(set(PLACEHOLDER_RE.findall(text))):
        warnings.append(f"Unfilled placeholder '{ph}'.")
    return warnings


# --------------------------------------------------------------------------- providers

def _call_gemini(system: str, user: str) -> str:
    if not settings.gemini_api_key:
        raise AIError("GEMINI_API_KEY is not set")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
    }
    for attempt in range(1, GEMINI_MAX_TRIES + 1):
        r = httpx.post(url, json=payload, headers={"x-goog-api-key": settings.gemini_api_key},
                       timeout=settings.ai_timeout_seconds)
        if r.status_code != 503 or attempt == GEMINI_MAX_TRIES:
            break
        time.sleep(GEMINI_RETRY_WAIT_SECONDS * attempt)
    if r.status_code != 200:
        raise AIError(f"Gemini returned HTTP {r.status_code} (try {attempt} of {GEMINI_MAX_TRIES}): {r.text[:200]}")
    try:
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as e:
        raise AIError(f"Unexpected Gemini response: {r.text[:200]}") from e


def _call_groq(system: str, user: str) -> str:
    if not settings.groq_api_key:
        raise AIError("GROQ_API_KEY is not set")
    r = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        json={
            "model": settings.groq_model,
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        timeout=settings.ai_timeout_seconds,
    )
    if r.status_code != 200:
        raise AIError(f"Groq returned HTTP {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]


def _call_ollama(system: str, user: str) -> str:
    r = httpx.post(
        f"{settings.ollama_url.rstrip('/')}/api/chat",
        json={
            "model": settings.ollama_model, "stream": False, "format": "json",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        timeout=max(settings.ai_timeout_seconds, 120),
    )
    if r.status_code != 200:
        raise AIError(f"Ollama returned HTTP {r.status_code}: {r.text[:200]}")
    return r.json()["message"]["content"]


PROVIDERS = {"gemini": _call_gemini, "groq": _call_groq, "ollama": _call_ollama}


def provider_label() -> str:
    p = settings.ai_provider
    if p == "gemini":
        return f"gemini:{settings.gemini_model}"
    if p == "groq":
        return f"groq:{settings.groq_model}"
    if p == "ollama":
        return f"ollama:{settings.ollama_model}"
    return "offline-template"


def _call_json(system: str, user: str) -> dict:
    fn = PROVIDERS.get(settings.ai_provider)
    if fn is None:
        raise AIError("offline")
    try:
        raw = fn(system, user)
    except httpx.HTTPError as e:
        raise AIError(f"Network error calling {settings.ai_provider}: {e.__class__.__name__}") from e
    raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise AIError("The AI did not return valid JSON") from e


# --------------------------------------------------------------------------- messages

def _system_prompt(channel: str, tone: str, kind: str) -> str:
    limit = "120 words" if channel == "email" and tone != "short" else "70 words"
    return f"""You write B2B outreach messages for {settings.business_name}.
STRICT RULES:
1. Use ONLY the facts given in LEAD_FACTS and OUR_BUSINESS. Never invent news, numbers,
   achievements, funding, awards, mutual connections, past meetings, or problems the lead has.
2. If a useful fact is missing, simply write without it. Never use placeholders like [Name].
3. You may describe what we offer. You may say how it *could* help a company in their industry,
   phrased as a possibility, not as a fact about them.
4. Tone: {tone}. Channel: {channel}. Message type: {kind.replace('_', ' ')}. Keep the body under {limit}.
5. End with one clear, low-pressure call to action and sign off as {settings.sender_name}.
6. Do NOT add an unsubscribe line; the system adds it.
Return JSON only: {{"subject": "...", "body": "..."}}. For linkedin, subject may be empty."""


def _offline_message(facts: dict, channel: str, tone: str, kind: str) -> tuple[str, str]:
    first = facts.get("First name", "")
    company = facts.get("Company", "")
    industry = facts.get("Industry", "")
    title = facts.get("Job title", "")
    greet = f"Hi {first}," if first else "Hello,"
    at_company = f" at {company}" if company else ""
    in_industry = f" in {industry.lower()}" if industry else ""
    offer = settings.business_offer

    if kind == "follow_up":
        prev = facts.get("Our previous message subject")
        ref = f" about \"{prev}\"" if prev else ""
        subject = f"Re: {prev}" if prev else f"Following up{(' - ' + company) if company else ''}"
        body = (
            f"{greet}\n\nI wanted to follow up on my earlier message{ref}. "
            f"If {'reducing manual work' + at_company if company else 'reducing manual work'} is on your list this quarter, "
            f"I'd be happy to share a short example of how {settings.business_name} helps teams{in_industry}.\n\n"
            f"Would a 15-minute call next week be useful? If the timing isn't right, no problem at all.\n\n"
            f"Best regards,\n{settings.sender_name}\n{settings.business_name}"
        )
    elif tone == "short" or channel == "linkedin":
        subject = f"Quick question{(' for ' + company) if company else ''}"
        body = (
            f"{greet}\n\nI work with {settings.business_name}. We help teams{in_industry} with {offer}. "
            f"Would you be open to a short chat to see if it could help{at_company}?\n\n"
            f"Thanks,\n{settings.sender_name}"
        )
    else:
        role_line = f" As {title}{at_company}, you likely" if title else " Many teams"
        warm = "I hope your week is going well. " if tone == "friendly" else ""
        subject = f"Saving time on manual work{(' at ' + company) if company else ''}"
        body = (
            f"{greet}\n\n{warm}I'm reaching out from {settings.business_name}. We provide {offer}."
            f"{role_line} see how much time repetitive tasks can take"
            f"{(' in ' + industry.lower()) if industry else ''}.\n\n"
            f"Would you be open to a 15-minute call to explore whether this could be useful{at_company}?\n\n"
            f"Best regards,\n{settings.sender_name}\n{settings.business_name}"
        )
    return subject, body


def generate_message(lead: Lead, channel: str = "email", tone: str = "professional",
                     kind: str = "initial", previous: Message | None = None) -> Draft:
    facts = build_facts(lead, previous)
    warnings: list[str] = []
    generated_by = provider_label()
    try:
        user = json.dumps({"LEAD_FACTS": facts, "OUR_BUSINESS": business_context()}, indent=2)
        out = _call_json(_system_prompt(channel, tone, kind), user)
        subject, body = str(out.get("subject", "")).strip(), str(out.get("body", "")).strip()
        if not body:
            raise AIError("The AI returned an empty message")
    except AIError as e:
        if str(e) != "offline":
            warnings.append(f"AI provider failed ({e}). An offline template was used instead.")
        generated_by = "offline-template"
        subject, body = _offline_message(facts, channel, tone, kind)

    warnings += grounding_check(f"{subject}\n{body}", facts)
    if channel == "email" and UNSUBSCRIBE_LINE not in body:
        body = f"{body}\n\n{UNSUBSCRIBE_LINE}"
    return Draft(subject[:200], body, generated_by, facts, warnings)


# --------------------------------------------------------------------------- summaries

def _offline_summary(lead: Lead) -> str:
    who = lead.full_name or "This contact"
    role = f", {lead.job_title}" if lead.job_title else ""
    company = f" at {lead.company}" if lead.company else ""
    extra = []
    if lead.industry:
        extra.append(f"in {lead.industry}")
    if lead.company_size:
        extra.append(f"about {lead.company_size} employees")
    if lead.city or lead.country:
        extra.append("based in " + ", ".join(x for x in (lead.city, lead.country) if x))
    ctx = f" ({'; '.join(extra)})" if extra else ""
    top = sorted(lead.reasons, key=lambda r: -r["points"])[:2]
    why = "; ".join(r["text"] for r in top if r["points"] > 0)
    action = {
        "High": "Contact soon with a personalised email.",
        "Medium": "Worth contacting after high-priority leads.",
        "Low": "Low priority: enrich the data or nurture later.",
    }[lead.priority]
    if lead.status == "unsubscribed":
        action = "Do not contact: this lead unsubscribed."
    return f"{who}{role}{company}{ctx}. Score {lead.score}/100 ({lead.priority}). Key reasons: {why or 'limited data'}. Suggested next step: {action}"


def summarize(lead: Lead) -> tuple[str, str]:
    facts = build_facts(lead)
    system = (
        "You are a sales assistant. Summarise the lead in 2-3 sentences using ONLY the given facts and "
        "score reasons, then suggest one next action. Do not invent anything. "
        'Return JSON only: {"summary": "..."}'
    )
    user = json.dumps({
        "LEAD_FACTS": facts,
        "SCORE": lead.score, "PRIORITY": lead.priority, "STATUS": lead.status,
        "SCORE_REASONS": [r["text"] for r in lead.reasons],
    }, indent=2)
    try:
        out = _call_json(system, user)
        text = str(out.get("summary", "")).strip()
        if text:
            return text, provider_label()
    except AIError:
        pass
    return _offline_summary(lead), "offline-template"
