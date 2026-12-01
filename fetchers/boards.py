"""Android roles from job boards (LinkedIn, Indeed) via JobSpy.

Boards can rate-limit or block GitHub's servers, so every search is allowed to
fail on its own without breaking the build.
"""
from __future__ import annotations

SITES = ["indeed", "linkedin"]
SEARCH_TERMS = ["android engineer", "android developer"]
RESULTS_PER_SEARCH = 50
HOURS_OLD = 24 * 30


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


def fetch() -> list[dict]:
    jobs = []
    for site in SITES:
        for term in SEARCH_TERMS:
            try:
                found = _search(site, term)
            except Exception as error:
                print(f"  {site} '{term}' failed: {error}")
                continue
            print(f"  {site} '{term}': {len(found)} results")
            jobs.extend(found)
    return [j for j in jobs if j["company"] and j["url"]]
