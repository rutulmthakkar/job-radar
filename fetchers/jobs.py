"""
Fetch Android-developer roles from Greenhouse, Lever, and Ashby.

Uses data/discovered_slugs.json (populated by fetchers/discover.py).
Falls back to data/company_slugs.json for hand-curated extras.
Fetches the job description text for each match so the application
prompt can include it without an extra round-trip.
"""
from __future__ import annotations
import collections, json, pathlib, requests, concurrent.futures as cf, re, html
from fetchers import boards, filters

ROOT = pathlib.Path(__file__).parent.parent
DISCOVERED = ROOT / "data" / "discovered_slugs.json"
MANUAL     = ROOT / "data" / "company_slugs.json"

KEYWORDS = re.compile(
    r"\b(android|kotlin|jetpack compose|mobile (engineer|developer|swe))\b", re.I,
)
NEG = re.compile(r"\b(designer|recruiter)\b", re.I)

UA = {"User-Agent": "job-radar/1.0 (+github actions)"}

def _strip_html(s: str) -> str:
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _to_iso(ms_epoch) -> str:
    """Convert milliseconds-since-epoch int to ISO-8601 UTC string."""
    try:
        import datetime
        return datetime.datetime.utcfromtimestamp(int(ms_epoch) / 1000).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return ""


def _greenhouse(slug, display):
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200: return []
        out = []
        for j in r.json().get("jobs", []):
            t = j["title"]
            if not KEYWORDS.search(t) or NEG.search(t): continue
            out.append({
                "company": display, "company_slug": slug, "ats": "greenhouse",
                "title": t,
                "location": (j.get("location") or {}).get("name", ""),
                "url": j["absolute_url"],
                "full_text": _strip_html(j.get("content", "")),
                "posted_at": j.get("first_published") or j.get("updated_at", ""),
            })
        return out
    except Exception:
        return []


def _lever(slug, display):
    url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200: return []
        out = []
        for j in r.json():
            t = j["text"]
            if not KEYWORDS.search(t) or NEG.search(t): continue
            jd = j.get("descriptionPlain") or _strip_html(j.get("description", ""))
            posted_at = _to_iso(j["createdAt"]) if j.get("createdAt") else ""
            extras = [jd] + [_strip_html(x.get("content", "")) for x in j.get("lists", [])]
            extras.append(j.get("additionalPlain", ""))
            out.append({
                "company": display, "company_slug": slug, "ats": "lever",
                "title": t,
                "location": (j.get("categories") or {}).get("location", ""),
                "url": j["hostedUrl"],
                "full_text": " ".join(extras),
                "posted_at": posted_at,
            })
        return out
    except Exception:
        return []


def _ashby(slug, display):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200: return []
        out = []
        for j in r.json().get("jobs", []):
            t = j.get("title", "")
            if not KEYWORDS.search(t) or NEG.search(t): continue
            out.append({
                "company": display, "company_slug": slug, "ats": "ashby",
                "title": t,
                "location": j.get("location", ""),
                "url": j.get("jobUrl", ""),
                "full_text": _strip_html(j.get("descriptionHtml", "")) + " " +
                    ((j.get("compensation") or {}).get("compensationTierSummary") or ""),
                "posted_at": j.get("publishedAt", ""),
            })
        return out
    except Exception:
        return []


def _load_targets():
    targets = []
    if DISCOVERED.exists():
        for h in json.loads(DISCOVERED.read_text()).get("discovered", []):
            targets.append((h["ats"], h["slug"], h["company"]))
    if MANUAL.exists():
        m = json.loads(MANUAL.read_text())
        for s in m.get("greenhouse", []):
            targets.append(("greenhouse", s, s.replace("-", " ").title()))
        for s in m.get("lever", []):
            targets.append(("lever", s, s.replace("-", " ").title()))
        for s in m.get("ashby", []):
            targets.append(("ashby", s, s.replace("-", " ").title()))
    seen = set(); uniq = []
    for t in targets:
        k = (t[0], t[1])
        if k in seen: continue
        seen.add(k); uniq.append(t)
    return uniq


FETCHERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby}


def fetch():
    targets = _load_targets()
    print(f"  Querying {len(targets)} ATS boards…")
    jobs = []
    with cf.ThreadPoolExecutor(max_workers=25) as pool:
        futs = [pool.submit(FETCHERS[ats], slug, name) for ats, slug, name in targets]
        for fut in cf.as_completed(futs):
            jobs.extend(fut.result())
    # company boards go first, so their copy of a duplicate job wins
    jobs += [job for job in boards.fetch()
             if KEYWORDS.search(job["title"]) and not NEG.search(job["title"])]
    print(f"  {len(jobs)} Android roles before filtering")
    kept, seen, dropped = [], set(), collections.Counter()
    for job in jobs:
        reason = filters.drop_reason(job)
        if reason:
            dropped[reason] += 1
            continue
        key = tuple(re.sub(r"\W", "", job[field].lower()) for field in ("company", "title", "location"))
        if key in seen:
            dropped["duplicate"] += 1
            continue
        seen.add(key)
        pay = filters.pay_range(job["full_text"])
        job["pay"] = f"${pay[0] // 1000}k-${pay[1] // 1000}k" if pay else ""
        job["jd"] = job.pop("full_text")[:6000]
        kept.append(job)
    print(f"  Dropped: {dict(dropped)}")
    return kept


if __name__ == "__main__":
    j = fetch()
    print(f"Total: {len(j)} Android roles")
