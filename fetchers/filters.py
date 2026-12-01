"""Decide whether a job is worth showing. Edit the settings to taste."""
from __future__ import annotations
import datetime as dt
import re

MAX_AGE_DAYS = 30
MIN_PAY = 160_000  # drops a job only if it lists a range whose top is below this

_TOO_SENIOR_OR_JUNIOR = re.compile(
    r"\b(staff|principal|distinguished|lead|head|manager|director|intern|internship|"
    r"junior|jr|new grad|early career|apprentice)\b", re.I)

_US = re.compile(
    r"\b(United States|USA|U\.S\.|US)\b|"
    r",\s*(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|"
    r"NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b|"
    r"(?i:\b(San Francisco|SF Bay|Bay Area|New York|NYC|Seattle|Bellevue|Austin|Boston|"
    r"Chicago|Denver|Atlanta|Los Angeles|Portland|San Jose|San Diego|Mountain View|"
    r"Palo Alto|Sunnyvale|Menlo Park|Redwood City|Dallas|Houston|Phoenix|Pittsburgh|"
    r"Philadelphia|Miami|Nashville|Raleigh|Washington)\b)")

_NOT_US = re.compile(
    r"\b(Canada|Toronto|Vancouver|Montreal|Waterloo|Ottawa|London|UK|United Kingdom|"
    r"India|Bangalore|Bengaluru|Germany|Berlin|France|Paris|Spain|Brazil|Mexico|Japan|"
    r"Tokyo|China|Taiwan|Taipei|Singapore|Australia|Sydney|Israel|Ireland|Dublin|"
    r"Netherlands|Poland|Argentina|Colombia|EMEA|APAC|Europe|Asia|Latin America|LATAM)\b",
    re.I)

# Phrases that rule out candidates who need visa sponsorship.
_BLOCKERS = [re.compile(p, re.I) for p in (
    r"\b(must be|requires?|only) (a )?(u\.?s\.?|united states) citizens?\b",
    r"\b(u\.?s\.?|united states) citizenship (is )?(required|needed)\b",
    r"\b(u\.?s\.? citizens?|green card holders?|permanent residents?) only\b",
    r"\b(security clearance|ts/sci)\b",
    r"\bITAR\b",  # export-controlled roles
    r"\bmust be (a |an )?(\(i\) )?u\.?s\.? (citizen|person|national)",
    r"\bu\.?s\.? government export (regulations|laws)\b",
    r"\b(unable|not able|cannot|can't|will not|won't|do not|don't|does not) "
    r"(to )?(currently )?(offer|provide|support )?\s*(visa |employment |immigration )?sponsor",
    r"\bno (visa |employment |immigration )?sponsorship\b",
    r"\bsponsorship (is )?(not|un)\s*(available|offered|provided)\b",
    r"\bwithout (the )?(need for )?(current or future )?(visa |employer |employment )?sponsorship\b",
)]

_MONEY = r"\$\s?(\d{2,3}(?:,\d{3})|\d{2,3}(?:\.\d)?\s?[kK])"
_RANGE = re.compile(_MONEY + r"(?:\s?USD)?\s*(?:-|–|—|to)\s*" + _MONEY)


def level_ok(title: str) -> bool:
    title = re.sub(r"member of (the )?technical staff", "", title, flags=re.I)
    if re.search(r"\bios\b", title, re.I) and not re.search(r"\bandroid\b", title, re.I):
        return False
    return not _TOO_SENIOR_OR_JUNIOR.search(title)


def in_us(location: str) -> bool:
    """True if any listed location is in the US. A bare 'Remote' or blank is kept."""
    if not location or location.strip().lower() in ("", "remote"):
        return True
    parts = re.split(r";|\||/|\bor\b", location)
    return any(_US.search(p) and not _NOT_US.search(p) for p in parts)


def needs_no_sponsorship(text: str) -> bool:
    text = text.replace("’", "'")
    return any(p.search(text) for p in _BLOCKERS)


def pay_range(text: str) -> tuple[int, int] | None:
    def to_number(raw: str) -> int:
        raw = raw.replace(",", "").strip()
        if raw[-1] in "kK":
            return int(float(raw[:-1]) * 1000)
        return int(raw)

    ranges = [(to_number(a), to_number(b)) for a, b in _RANGE.findall(text)]
    yearly = [r for r in ranges if 50_000 <= r[0] <= r[1] <= 1_000_000]
    return max(yearly, key=lambda r: r[1]) if yearly else None


def is_fresh(posted_at: str, now: dt.datetime | None = None) -> bool:
    try:
        posted = dt.datetime.fromisoformat(posted_at.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return True  # unknown date: the board still lists it, so keep it
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=dt.timezone.utc)
    now = now or dt.datetime.now(dt.timezone.utc)
    return (now - posted).days <= MAX_AGE_DAYS


def drop_reason(job: dict) -> str | None:
    """Why a job is filtered out, or None to keep it.

    job needs: title, location, full_text, posted_at.
    """
    pay = pay_range(job["full_text"])
    if not level_ok(job["title"]):
        return "level"
    if not in_us(job["location"]):
        return "location"
    if not is_fresh(job["posted_at"]):
        return "too old"
    if needs_no_sponsorship(job["full_text"]):
        return "work authorization"
    if pay and pay[1] < MIN_PAY:
        return "pay"
    return None
