"""Read job boards. Each function returns a list of postings, or None if the board did not answer."""
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

import requests

from . import filters

HEADERS = {"User-Agent": "cyber-newgrad-jobs (+https://github.com/riddhinsanghvi/cyber-newgrad-jobs)"}
MAX_BYTES = 60_000_000


class Gone(Exception):
    """The site says this job board does not exist."""


def fetch(url, payload=None, board=False):
    """JSON from a URL, or None. Retries once on a slow or busy host. Never follows redirects."""
    wait = 3
    for attempt in range(2):
        try:
            with requests.request("POST" if payload else "GET", url, json=payload, headers=HEADERS,
                                  timeout=(10, 40), allow_redirects=False, stream=True) as r:
                if r.status_code == 200:
                    body = b""
                    for chunk in r.iter_content(1 << 16):
                        body += chunk
                        if len(body) > MAX_BYTES:
                            return None
                    return json.loads(body)
                if board and r.status_code == 404:
                    raise Gone
                if r.status_code not in (429, 500, 502, 503, 504):
                    print(f"  HTTP {r.status_code} {url[:110]}")
                    return None
                why = f"HTTP {r.status_code}"
                if r.status_code == 429:  # asked too fast: wait as long as the site says
                    after = r.headers.get("Retry-After", "")
                    wait = min(int(after), 60) if after.isdigit() else 15
        except (requests.RequestException, ValueError) as e:
            why = type(e).__name__
        if attempt == 0:
            time.sleep(wait)
    print(f"  {why} twice {url[:110]}")
    return None


def _day(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat()
    return value[:10] if isinstance(value, str) and re.match(r"\d{4}-\d\d-\d\d", value) else ""


def _places(items):
    return "; ".join(dict.fromkeys(x.strip() for x in items if isinstance(x, str) and x.strip()))


def greenhouse(c):
    """The list has no descriptions, which keeps it small. Read one only when the title could qualify."""
    api = f"https://boards-api.greenhouse.io/v1/boards/{c['slug']}/jobs"
    data = fetch(api, board=True)
    if not isinstance(data, dict) or "jobs" not in data:
        return None
    out = []
    for j in data["jobs"]:
        title, where = j.get("title") or "", (j.get("location") or {}).get("name") or ""
        job = {"title": title, "location": where, "url": f"https://job-boards.greenhouse.io/{c['slug']}/jobs/{j['id']}",
               "posted": _day(j.get("first_published")), "description": "", "company": (j.get("company_name") or "").strip()}
        out.append(job)
        vague = where.strip().lower() in ("", "remote", "hybrid", "in-office", "distributed")
        if not filters.worth_reading(title, where if not vague else "Remote", c.get("security_company")):
            continue
        full = fetch(f"{api}/{j['id']}")
        if not full:
            out.pop()
            continue
        job["description"] = full.get("content") or ""
        if vague:
            job["location"] = _places([where] + [o.get("location") or o.get("name") for o in full.get("offices") or []])
    return out


def lever(c):
    data = fetch(f"https://api.lever.co/v0/postings/{c['slug']}?mode=json", board=True)
    if not isinstance(data, list):
        return None
    out = []
    for j in data:
        cats = j.get("categories") or {}
        where = _places([cats.get("location")] + (cats.get("allLocations") or []))
        country = (j.get("country") or "").upper()
        if country and country != "US" and where.lower() == "remote":
            where = f"{country} only"
        lists = "\n".join(f"{s.get('text', '')}\n{s.get('content', '')}" for s in j.get("lists") or [])
        out.append({"title": j.get("text") or "", "location": where,
                    "url": f"https://jobs.lever.co/{c['slug']}/{j['id']}", "posted": _day(j.get("createdAt")),
                    "description": f"{j.get('descriptionPlain') or ''}\n{lists}\n{j.get('additionalPlain') or ''}"})
    return out


def ashby(c):
    data = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{c['slug']}", board=True)
    if not isinstance(data, dict) or "jobs" not in data:
        return None
    out = []
    for j in data["jobs"]:
        if j.get("isListed") is False:
            continue
        spots = []
        for spot in [j] + (j.get("secondaryLocations") or []):
            country = (((spot.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or "").strip()
            name = spot.get("location") or ""
            spots.append(name if not country or country.lower() in name.lower() else f"{name}, {country}")
        out.append({"title": j.get("title") or "", "location": _places(spots),
                    "url": f"https://jobs.ashbyhq.com/{c['slug']}/{j['id']}", "posted": _day(j.get("publishedAt")),
                    "description": j.get("descriptionPlain") or ""})
    return out


WORKDAY_PAUSE = 1.5  # seconds between requests; Workday refuses faster callers


def workday(c):
    """Workday lists hide the description, so read it only for titles that could qualify."""
    host = f"https://{c['tenant']}.{c['instance']}.myworkdayjobs.com"
    api = f"{host}/wday/cxs/{c['tenant']}/{c['board']}"
    paths, answered = {}, False
    for term in ("security", "cyber new grad"):
        for offset in (0, 20):
            time.sleep(WORKDAY_PAUSE)
            data = fetch(f"{api}/jobs", {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term})
            if not isinstance(data, dict):
                if not answered:
                    return None  # refused at the first request, so leave this site alone
                break
            answered = True
            found = data.get("jobPostings") or []
            for j in found:
                path = j.get("externalPath") or ""
                if re.fullmatch(r"/job/[^\s?#\\]+", path) and ".." not in path:
                    paths[path] = j
            if len(found) < 20:
                break
    out = []
    for path, j in paths.items():
        title, listed = j.get("title") or "", j.get("locationsText") or ""
        if not filters.title_ok(title, c.get("security_company")) or filters.level(title) == "intern":
            continue
        if filters.FOREIGN.search(listed) and not filters.is_us(listed):
            continue
        time.sleep(WORKDAY_PAUSE)
        info = (fetch(f"{api}{path}") or {}).get("jobPostingInfo")
        if not info:
            continue
        where = _places([info.get("location")] + (info.get("additionalLocations") or []))
        country = (info.get("country") or {}).get("descriptor") or ""
        if country == "United States of America" and not filters.is_us(where):
            where += ", United States"
        out.append({"title": title, "location": where, "url": f"{host}/{c['board']}{path}",
                    "posted": _day(info.get("startDate")), "description": info.get("jobDescription") or ""})
    return out


def workday_open(url):
    """Is this Workday posting still up? Its search shows only the newest results, so absence proves nothing."""
    m = re.fullmatch(r"(https://([\w-]+)\.wd\d+\.myworkdayjobs\.com)/([\w-]+)(/job/[^\s?#]+)", url)
    if not m:
        return False
    info = (fetch(f"{m[1]}/wday/cxs/{m[2]}/{m[3]}{m[4]}") or {}).get("jobPostingInfo") or {}
    return bool(info) and info.get("canApply", True) is not False


def smartrecruiters(c):
    api = f"https://api.smartrecruiters.com/v1/companies/{c['slug']}/postings"
    data = fetch(f"{api}?q=security&country=us&limit=100")
    if not isinstance(data, dict) or "content" not in data:
        return None
    out = []
    for j in data["content"]:
        title, spot = j.get("name") or "", j.get("location") or {}
        if not filters.title_ok(title, c.get("security_company")) or filters.level(title) == "intern":
            continue
        sections = (((fetch(f"{api}/{j['id']}") or {}).get("jobAd") or {}).get("sections") or {}).values()
        out.append({"title": title, "location": ", ".join(x for x in (spot.get("city"), spot.get("region"), "United States") if x),
                    "url": f"https://jobs.smartrecruiters.com/{c['slug']}/{j['id']}", "posted": _day(j.get("releasedDate")),
                    "description": "\n".join(f"{x.get('title', '')}\n{x.get('text', '')}" for x in sections)})
    return out


def amazon(c):
    out = []
    for offset in range(0, 500, 100):
        data = fetch(f"https://www.amazon.jobs/en/search.json?base_query={c['slug']}&country=USA&result_limit=100&offset={offset}&sort=recent")
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            return out or None
        for j in data["jobs"]:
            if not str(j.get("job_path", "")).startswith("/"):
                continue
            try:
                posted = datetime.strptime(" ".join((j.get("posted_date") or "").split()), "%B %d, %Y").date().isoformat()
            except ValueError:
                posted = ""
            out.append({"title": j.get("title") or "", "location": f"{j.get('normalized_location') or ''}, United States",
                        "url": f"https://www.amazon.jobs{j['job_path']}", "posted": posted,
                        "description": f"{j.get('description') or ''}<br/>Basic qualifications<br/>{j.get('basic_qualifications') or ''}"
                                       f"<br/>Preferred qualifications<br/>{j.get('preferred_qualifications') or ''}"})
        if len(data["jobs"]) < 100:
            break
    return out


def muse(c):
    """The Muse, a job site with a public API, covers employers on any system. Entry level only."""
    out = []
    for group in ("Computer and IT", "Software Engineering", "Science and Engineering", "Data and Analytics"):
        for page in range(60):
            data = fetch("https://www.themuse.com/api/public/jobs?" + urlencode(
                {"category": group, "level": "Entry Level", "page": page, "descending": "true"}))
            if not isinstance(data, dict) or not data.get("results"):
                break
            for j in data["results"]:
                link = (j.get("refs") or {}).get("landing_page") or ""
                out.append({"title": j.get("name") or "", "url": link, "posted": _day(j.get("publication_date")),
                            "company": (j.get("company") or {}).get("name") or "",
                            "location": _places(x.get("name") for x in j.get("locations") or []),
                            "description": j.get("contents") or "", "entry_level": True})
            if page + 1 >= data.get("page_count", 0):
                break
            time.sleep(0.5)
    return out or None


READERS = {"muse": muse, "greenhouse": greenhouse, "lever": lever, "ashby": ashby, "workday": workday,
           "smartrecruiters": smartrecruiters, "amazon": amazon}


def job_key(url):
    """One id per posting, the same whichever source it came from."""
    u = urlsplit(url)
    host = u.netloc.lower()
    m = re.search(r"gh_jid=(\d+)", u.query) or ("greenhouse.io" in host and re.search(r"/jobs/(\d+)", u.path))
    if m:
        return f"gh:{m.group(1)}"
    m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", u.path)
    if m and ("lever.co" in host or "ashbyhq.com" in host):
        return m.group(0)
    if "myworkdayjobs.com" in host:
        return f"wd:{host.split('.')[0]}:{re.sub(r'-[0-9]$', '', u.path.rstrip('/').rsplit('_', 1)[-1]).lower()}"
    return f"{host}{u.path.rstrip('/')}" + (f"?{u.query}" if u.query else "")
