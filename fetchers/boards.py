"""Android roles from job boards (LinkedIn, Indeed) via JobSpy.

Boards can rate-limit or block GitHub's servers, so every search is allowed to
fail on its own without breaking the build.
"""
from __future__ import annotations
import json
import pathlib
import re
import time

SITES = ["indeed", "linkedin"]
SEARCH_TERMS = ["android engineer", "android developer"]
RESULTS_PER_SEARCH = 50
HOURS_OLD = 24 * 30
ATTEMPTS = 3
RETRY_WAIT_SECONDS = 90
PREVIOUS = pathlib.Path(__file__).parent.parent / "site" / "companies.json"


def _text(value) -> str:
    """JobSpy returns NaN/None for missing values."""
    return "" if value is None or value != value else str(value)


def to_job(row: dict) -> dict:
    return {
        "company": _text(row.get("company")),
        "ats": _text(row.get("site")),
        "title": _text(row.get("title")),
        "location": _text(row.get("location")),
        "url": _text(row.get("job_url_direct")) or _text(row.get("job_url")),
        "full_text": _text(row.get("description")),
        "posted_at": _text(row.get("date_posted")),
    }


def _search(site: str, term: str) -> list[dict]:
    from jobspy import scrape_jobs

    table = scrape_jobs(
        site_name=[site], search_term=term, location="United States",
        country_indeed="USA", results_wanted=RESULTS_PER_SEARCH,
        hours_old=HOURS_OLD, linkedin_fetch_description=True)
    return [to_job(row) for row in table.to_dict("records")]


def _search_with_retry(site: str, term: str) -> list[dict]:
    """Retry when a search errors or comes back empty (usually rate limiting)."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            found = _search(site, term)
            print(f"  {site} '{term}' attempt {attempt}: {len(found)} results")
            if found:
                return found
        except Exception as error:
            print(f"  {site} '{term}' attempt {attempt} failed: {error}")
        if attempt < ATTEMPTS:
            time.sleep(RETRY_WAIT_SECONDS * attempt)
    return []


def _key(company: str, title: str, location: str) -> tuple:
    return tuple(re.sub(r"\W", "", part.lower()) for part in (company, title, location))


def fill_missing_descriptions(jobs: list[dict]) -> None:
    """Reuse a description saved by an earlier run if this run couldn't load it.

    Jobs still missing one are fetched again on the next scheduled run.
    """
    if not PREVIOUS.exists():
        return
    saved = {_key(c["company"], j["title"], j["location"]): j["jd"]
             for c in json.loads(PREVIOUS.read_text())["companies"]
             for j in c["jobs"] if j.get("jd")}
    for job in jobs:
        if not job["full_text"]:
            job["full_text"] = saved.get(_key(job["company"], job["title"], job["location"]), "")


def fetch() -> list[dict]:
    jobs = [job for site in SITES for term in SEARCH_TERMS
            for job in _search_with_retry(site, term)]
    jobs = [j for j in jobs if j["company"] and j["url"]]
    fill_missing_descriptions(jobs)
    # copies with a description go first, so deduplication keeps them
    return sorted(jobs, key=lambda j: not j["full_text"])
