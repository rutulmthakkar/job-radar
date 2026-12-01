"""Email jobs that haven't been emailed before. Run after build.py.

Needs the SMTP_USER and SMTP_PASSWORD environment variables (a Gmail address and
app password). Without them nothing is sent and nothing is marked as seen.
"""
from __future__ import annotations
import json, os, pathlib, smtplib
from email.message import EmailMessage

ROOT = pathlib.Path(__file__).parent
COMPANIES = ROOT / "site" / "companies.json"
SEEN = ROOT / "data" / "seen_jobs.json"
MIN_SCORE = 50
MAX_PER_EMAIL = 40


def new_jobs(companies: list[dict], seen: set[str]) -> list[dict]:
    found = {}
    for company in companies:
        if company.get("avoid"):  # recent layoffs
            continue
        for job in company["jobs"]:
            if job["url"] not in seen and job.get("match", 0) >= MIN_SCORE:
                found[job["url"]] = {**job, "company": company["company"],
                                     "sponsor": company.get("perm_count", 0) > 0}
    # best match first, newest first among equals
    return sorted(found.values(), key=lambda j: (j.get("match", 0), j.get("posted_at", "")),
                  reverse=True)


def format_email(jobs: list[dict]) -> str:
    blocks = []
    for job in jobs:
        sponsor = "has PERM history" if job["sponsor"] else "sponsorship unknown"
        blocks.append(
            f"{job['match']}% | {job['company']} | {job['title']}\n"
            f"{job['location'] or 'Location not listed'} | {job.get('pay') or 'pay not listed'} | "
            f"posted {job.get('posted_at', '')[:10] or 'unknown'} | {sponsor}\n"
            f"{job['url']}")
    return "\n\n".join(blocks)


def send(subject: str, body: str, user: str, password: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = user
    message["To"] = user
    message.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(user, password)
        server.send_message(message)


def main() -> None:
    user, password = os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD")
    if not user or not password:
        print("Email not configured; skipping alerts.")
        return

    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() else set()
    jobs = new_jobs(json.loads(COMPANIES.read_text())["companies"], seen)
    if not jobs:
        print("No new jobs.")
        return

    batch = jobs[:MAX_PER_EMAIL]  # the rest go out on the next run
    send(f"Job Radar: {len(batch)} new Android roles", format_email(batch), user, password)
    SEEN.write_text(json.dumps(sorted(seen | {j["url"] for j in batch}), indent=1))
    print(f"Emailed {len(batch)} jobs.")


if __name__ == "__main__":
    main()
