"""Read job boards. Each function returns a list of postings, or None if the board did not answer."""
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests

from . import filters

HEADERS = {"User-Agent": "cyber-newgrad-jobs (+https://github.com/riddhinsanghvi/cyber-newgrad-jobs)"}
MAX_BYTES = 60_000_000


def fetch(url, payload=None):
    """JSON from a URL, or None. Retries once on a slow or busy host. Never follows redirects."""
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
                if r.status_code not in (429, 500, 502, 503, 504):
                    return None
        except (requests.RequestException, ValueError):
            pass
        if attempt == 0:
            time.sleep(3)
    return None


def _day(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat()
    return value[:10] if isinstance(value, str) and re.match(r"\d{4}-\d\d-\d\d", value) else ""


def _places(items):
    return "; ".join(dict.fromkeys(x.strip() for x in items if isinstance(x, str) and x.strip()))


def greenhouse(c):
    data = fetch(f"https://boards-api.greenhouse.io/v1/boards/{c['slug']}/jobs?content=true")
    if not isinstance(data, dict) or "jobs" not in data:
        return None
    out = []
    for j in data["jobs"]:
        where = (j.get("location") or {}).get("name") or ""
        if not where or where.strip().lower() in ("remote", "hybrid", "in-office", "distributed"):
            where = _places([where] + [o.get("location") or o.get("name") for o in j.get("offices") or []])
        out.append({"title": j.get("title") or "", "location": where,
                    # The vendor's own address always works; a company's custom link may not.
                    "url": f"https://job-boards.greenhouse.io/{c['slug']}/jobs/{j['id']}",
                    "posted": _day(j.get("first_published")), "description": j.get("content") or ""})
    return out


def lever(c):
    data = fetch(f"https://api.lever.co/v0/postings/{c['slug']}?mode=json")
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
    data = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{c['slug']}")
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


def workday(c):
    """Workday lists hide the description, so read it only for titles that could qualify."""
    host = f"https://{c['tenant']}.{c['instance']}.myworkdayjobs.com"
    api = f"{host}/wday/cxs/{c['tenant']}/{c['board']}"
    paths, answered = {}, False
    for term in ("cyber", "security", "new grad security"):
        for offset in (0, 20, 40):
            data = fetch(f"{api}/jobs", {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term})
            if not isinstance(data, dict):
                break
            answered = True
            found = data.get("jobPostings") or []
            for j in found:
                path = j.get("externalPath") or ""
                if re.fullmatch(r"/job/[^\s?#\\]+", path) and ".." not in path:
                    paths[path] = j
            if len(found) < 20:
                break
            time.sleep(0.3)
    if not answered:
        return None
    out = []
    for path, j in paths.items():
        title = j.get("title") or ""
        if not filters.title_ok(title, c.get("security_company")) or filters.level(title) == "intern":
            continue
        info = (fetch(f"{api}{path}") or {}).get("jobPostingInfo")
        if not info:
            continue
        where = _places([info.get("location")] + (info.get("additionalLocations") or []))
        country = (info.get("country") or {}).get("descriptor") or ""
        if country == "United States of America" and not filters.is_us(where):
            where += ", United States"
        out.append({"title": title, "location": where, "url": f"{host}/{c['board']}{path}",
                    "posted": _day(info.get("startDate")), "description": info.get("jobDescription") or ""})
        time.sleep(0.2)
    return out


def workday_open(url):
    """Is this Workday posting still up? Its search shows only the newest results, so absence proves nothing."""
    m = re.fullmatch(r"(https://([\w-]+)\.wd\d+\.myworkdayjobs\.com)/([\w-]+)(/job/[^\s?#]+)", url)
    if not m:
        return False
    info = (fetch(f"{m[1]}/wday/cxs/{m[2]}/{m[3]}{m[4]}") or {}).get("jobPostingInfo") or {}
    return bool(info) and info.get("canApply", True) is not False


READERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "workday": workday}


def read_feed(url, include_internships=False):
    """The public HackedRico list. Its rows were already checked by that project."""
    data = fetch(url)
    if not isinstance(data, list):
        return None
    kinds = {"newgrad": "newgrad", "earlycareer": "early"}
    if include_internships:
        kinds["intern"] = "intern"
    out = []
    for r in data:
        # That list also covers general cloud and presales jobs. This one is security only.
        if isinstance(r, dict) and r.get("category") in ("Cloud Engineering", "Solutions Architecture"):
            continue
        if not isinstance(r, dict) or r.get("closed") or r.get("type") not in kinds:
            continue
        if not all(isinstance(r.get(k), str) for k in ("company", "role", "location", "url")):
            continue
        out.append({"company": r["company"], "title": r["role"], "location": r["location"], "url": r["url"],
                    "level": kinds[r["type"]], "posted": _day(r.get("date_added")),
                    "clearance": bool(r.get("clearance"))})
    return out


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
