"""Write the job tables into README.md between the JOBS markers."""
import html
import re
from datetime import date, timedelta
from urllib.parse import urlsplit

START, END = "<!-- JOBS_START -->", "<!-- JOBS_END -->"


def cell(text, limit=110):
    """Employer text is untrusted: strip anything that could become markup or break the table."""
    text = " ".join(str(text or "").split())
    text = text if len(text) <= limit else text[:limit - 3].rstrip() + "..."
    return re.sub(r"([\\`*_\[\]|~@#])", lambda m: f"&#{ord(m.group(1))};", html.escape(text, quote=False))


def safe_url(url):
    u = urlsplit(url)
    ok = u.scheme == "https" and u.netloc and not re.search(r"[\s<>\"'()\\|`]", url)
    return url.replace("&", "&amp;") if ok else ""


def is_new(job, today):
    return job["first_seen"][:10] >= (today - timedelta(days=1)).isoformat() and \
        (job["posted"] or job["first_seen"][:10]) >= (today - timedelta(days=3)).isoformat()


def grouped(jobs):
    """One row per company and title. Employers often repost the same job for each city."""
    groups = {}
    for j in sorted(jobs, key=lambda j: j["posted"] or j["first_seen"][:10], reverse=True):
        groups.setdefault((j["company"].lower(), " ".join(j["title"].lower().split())), []).append(j)
    return sorted(groups.values(), key=lambda g: g[0]["stars"], reverse=True)


def table(jobs):
    if not jobs:
        return "_Nothing right now._\n"
    lines = ["| Fit | Company | Role | Location | Posted | Apply |", "| --- | --- | --- | --- | --- | --- |"]
    for g in grouped(jobs):
        j = g[0]
        marks = (" 🇺🇸" if any(x["clearance"] for x in g) else "") + (" 🚫" if any(x["no_sponsorship"] for x in g) else "")
        places = "; ".join(dict.fromkeys(x["location"] for x in g))
        links = " ".join(f'<a href="{safe_url(x["url"])}">{"Apply" if i == 0 else i + 1}</a>'
                         for i, x in enumerate(g[:6]) if safe_url(x["url"]))
        when = date.fromisoformat(j["posted"] or j["first_seen"][:10])
        lines.append(f"| {'★' * j['stars']} | {cell(j['company'], 50)} | {cell(j['title'])}{marks}<br><sub>{j['category']}</sub> "
                     f"| {cell(places, 90)} | {when:%b} {when.day} | {links} |")
    return "\n".join(lines) + "\n"


def build(jobs, when, today, companies=0):
    live = [j for j in jobs if not j.get("closed_on")]
    new = [j for j in live if is_new(j, today)]
    grad = [j for j in live if j["level"] == "newgrad"]
    early = [j for j in live if j["level"] == "early"]
    interns = [j for j in live if j["level"] == "intern"]
    closed = sorted((j for j in jobs if j.get("closed_on")), key=lambda j: j["closed_on"], reverse=True)
    n = lambda rows: len(grouped(rows))
    out = [f"**{n(grad)}** new grad · **{n(early)}** early career · **{n(new)}** new since yesterday · **{companies:,}** company job boards read · last checked {when}\n",
           f"## New since yesterday ({n(new)})\n", table(new),
           f"## New grad ({n(grad)})\n", table(grad), f"## Early career ({n(early)})\n", table(early)]
    if interns:
        out += [f"## Internships ({n(interns)})\n", table(interns)]
    if closed:
        out += [f"<details><summary>Closed recently ({len(closed)})</summary>\n",
                "| Company | Role | Closed |", "| --- | --- | --- |",
                *[f"| {cell(j['company'], 50)} | {cell(j['title'])} | {j['closed_on']} |" for j in closed[:200]],
                "\n</details>\n"]
    return "\n".join(out)


def write(path, jobs, when, today, companies=0):
    text = path.read_text()
    head, rest = text.split(START, 1)
    tail = rest.split(END, 1)[1]
    path.write_text(f"{head}{START}\n\n{build(jobs, when, today, companies)}\n{END}{tail}")
