"""Generate SYNTHETIC lead CSVs for demos and tests.

All people and companies are fictional. Every email/website uses the reserved
".example" top-level domain (RFC 2606), so no real organisation or inbox is used.
Seeded, so the output is the same on every run.

    python scripts/generate_sample_data.py
Creates:
    data/sample_leads.csv          60 leads + a few deliberate problems (in-file duplicates, invalid rows)
    data/sample_leads_batch2.csv   a second batch that overlaps with the first (to demo duplicate detection)
"""
from __future__ import annotations

import csv
import random
import re
from pathlib import Path

from faker import Faker

OUT = Path(__file__).resolve().parent.parent / "data"
SEED = 2026

PK_FIRST = ["Ayesha", "Hamza", "Fatima", "Usman", "Zainab", "Bilal", "Hira", "Saad", "Mahnoor", "Ali",
            "Sana", "Omar", "Iqra", "Danish", "Maryam", "Hassan", "Areeba", "Fahad", "Noor", "Taha"]
PK_LAST = ["Khan", "Ahmed", "Malik", "Qureshi", "Siddiqui", "Sheikh", "Butt", "Raza", "Hussain", "Chaudhry",
           "Mirza", "Abbasi", "Javed", "Iqbal", "Farooq"]
INDUSTRIES = ["E-commerce", "Logistics", "Healthcare", "Real Estate", "Education", "Retail",
              "Manufacturing", "Hospitality", "Finance", "Software"]
TITLES = ["CEO", "Founder", "Co-Founder", "Managing Director", "COO", "Head of Operations",
          "Director of Sales", "VP Marketing", "Operations Manager", "Marketing Manager",
          "HR Manager", "Customer Support Lead", "Sales Executive", "Business Analyst", "Accountant"]
SOURCES = ["referral", "inbound", "website", "event", "linkedin", "cold_list"]
LOCATIONS = [("Karachi", "Pakistan"), ("Lahore", "Pakistan"), ("Islamabad", "Pakistan"),
             ("Faisalabad", "Pakistan"), ("Dubai", "UAE"), ("Riyadh", "Saudi Arabia"),
             ("London", "United Kingdom"), ("Manchester", "United Kingdom"), ("Austin", "USA"),
             ("Toronto", "Canada")]
NOTES = [
    "", "", "", "Asked for pricing at the stall.", "Interested in automating invoice processing.",
    "Requested a demo next month.", "Downloaded our automation checklist.",
    "Looking for help with order tracking emails.", "Met briefly, no clear need yet.",
    "Budget planning starts in Q1.", "",
]
TAGS = ["smb", "enterprise", "webinar-dec", "expo-2026", "partner-referral", "newsletter", ""]
COMPANY_WORDS = ["Bright", "Swift", "Green", "Blue", "Prime", "Nova", "Crescent", "Summit", "Indus",
                 "Falcon", "Cedar", "Orbit", "Pearl", "Silver", "Zenith", "Harbor"]
COMPANY_NOUNS = {"E-commerce": "Mart", "Logistics": "Freight", "Healthcare": "Care", "Real Estate": "Estates",
                 "Education": "Academy", "Retail": "Stores", "Manufacturing": "Works", "Hospitality": "Hotels",
                 "Finance": "Capital", "Software": "Labs"}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def make_lead(rng: random.Random, fake: Faker, used: set[str]) -> dict:
    industry = rng.choice(INDUSTRIES)
    while True:
        w1, w2 = rng.sample(COMPANY_WORDS, 2)
        company = f"{w1}{rng.choice(['', ' '])}{w2} {COMPANY_NOUNS[industry]}"
        if company not in used:
            used.add(company)
            break
    domain = f"{slug(company)}.example"
    city, country = rng.choice(LOCATIONS)
    if country == "Pakistan":
        first, last = rng.choice(PK_FIRST), rng.choice(PK_LAST)
        phone = f"+92 3{rng.randint(0, 4)}{rng.randint(0, 9)} {rng.randint(1000000, 9999999)}"
    else:
        first, last = fake.first_name(), fake.last_name()
        phone = fake.numerify("+1 (###) ###-####") if country in ("USA", "Canada") else fake.numerify("+44 7### ######")
    size = rng.choice([4, 8, 15, 25, 40, 60, 85, 120, 200, 350, 600, 1200])
    return {
        "first_name": first,
        "last_name": last,
        "email": f"{slug(first)}.{slug(last)}@{domain}",
        "phone": phone if rng.random() > 0.15 else "",
        "job_title": rng.choice(TITLES),
        "company": company,
        "website": f"https://www.{domain}" if rng.random() > 0.2 else "",
        "industry": industry,
        "company_size": size if rng.random() > 0.1 else "",
        "city": city,
        "country": country,
        "source": rng.choice(SOURCES),
        "tags": rng.choice(TAGS),
        "notes": rng.choice(NOTES),
    }


FIELDS = ["first_name", "last_name", "email", "phone", "job_title", "company", "website",
          "industry", "company_size", "city", "country", "source", "tags", "notes"]


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    rng = random.Random(SEED)
    fake = Faker(["en_US", "en_GB"])
    Faker.seed(SEED)
    used: set[str] = set()
    leads = [make_lead(rng, fake, used) for _ in range(60)]

    batch1 = list(leads)
    # Deliberate problems so duplicate detection and validation can be demonstrated:
    d = dict(leads[3]); d["email"] = d["email"].upper(); d["notes"] = "Same person, email typed in capitals."
    batch1.append(d)                                                     # exact dup (email, case)
    if not leads[7]["phone"]:
        leads[7]["phone"] = "+92 300 1112223"
    d = dict(leads[7]); d["email"] = ""
    d["phone"] = re.sub(r"[^\d+]", "", d["phone"])                     # same number, no spaces/dashes
    batch1.append(d)                                                     # exact dup (phone)
    batch1.append({**dict.fromkeys(FIELDS, ""), "first_name": "No", "last_name": "Contact",
                   "company": "Ghost Traders"})                          # invalid: no email/phone
    batch1.append({**dict.fromkeys(FIELDS, ""), "first_name": "Bad", "last_name": "Email",
                   "email": "bad-email-at-nowhere", "company": "Typo Inc"})  # invalid email
    write(OUT / "sample_leads.csv", batch1)

    # Batch 2: 12 fresh leads + overlaps written in a different format.
    batch2 = [make_lead(rng, fake, used) for _ in range(12)]
    a = dict(leads[10]); a["email"] = "  " + a["email"].title() + " "; batch2.append(a)     # exact (email)
    b = dict(leads[15]); b["email"] = f"{slug(b['first_name'])}@{b['email'].split('@')[1]}"  # new email,
    b["first_name"] = b["first_name"] + "h" if not b["first_name"].endswith("h") else b["first_name"][:-1]
    b["phone"] = ""; batch2.append(b)                                    # likely (same domain + similar name)
    c = dict(leads[20]); c["email"] = f"{slug(c['first_name'])}.{slug(c['last_name'])}@personalmail.example"
    c["website"] = ""; c["company"] = c["company"] + " Pvt Ltd"; c["phone"] = ""
    batch2.append(c)                                                     # likely (similar company + name)
    write(OUT / "sample_leads_batch2.csv", batch2)
    print(f"Wrote {len(batch1)} rows to sample_leads.csv and {len(batch2)} rows to sample_leads_batch2.csv")


if __name__ == "__main__":
    main()
