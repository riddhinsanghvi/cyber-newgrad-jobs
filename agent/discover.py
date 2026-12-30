"""Find companies nobody listed by hand.

Common Crawl is a free public index of the web. Every company on Greenhouse,
Lever or Ashby has a public page such as jobs.lever.co/<company>, so listing
the pages under those hosts gives the companies.
"""
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

import requests

INDEX = "https://index.commoncrawl.org"
HOSTS = {"ashby": ["jobs.ashbyhq.com"], "lever": ["jobs.lever.co"],
         "greenhouse": ["job-boards.greenhouse.io", "boards.greenhouse.io"]}
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%-]{0,80}")
NOT_A_COMPANY = {"embed", "robots.txt", "favicon.ico", "sitemap.xml", "api", "static", "assets", "_next", "users", "jobs", "search"}


def _get(path, params=None):
    for attempt in range(2):
        time.sleep(1.5 + attempt * 8)  # the index asks callers to go slowly
        try:
            r = requests.get(f"{INDEX}{path}", params=params, timeout=(15, 180),
                             headers={"User-Agent": "cyber-newgrad-jobs (+https://github.com/riddhinsanghvi/cyber-newgrad-jobs)"})
            if r.status_code == 200:
                return r.text
            print(f"  index HTTP {r.status_code} {path} {params}")
            if r.status_code == 404:
                return ""  # nothing captured there
        except requests.RequestException as e:
            print(f"  index {type(e).__name__} {path} {params}")
    return None


def slug_of(url):
    u = urlsplit(url)
    if u.path.startswith("/embed"):
        slug = (parse_qs(u.query).get("for") or [""])[0]
    else:
        slug = u.path.strip("/").split("/")[0]
    return slug if SLUG.fullmatch(slug) and slug.lower() not in NOT_A_COMPANY else ""


def explore(progress, crawls=2, budget=600):
    """Read index pages not read before, for up to `budget` seconds. Returns {platform: new slugs}.

    The index is often overloaded, so `progress` remembers which pages are done
    and the next full search carries on from there. New monthly crawls are
    picked up by themselves.
    """
    deadline = time.monotonic() + budget
    found = {kind: set() for kind in HOSTS}
    ids = [c["id"] for c in json.loads(_get("/collinfo.json") or "[]")][:crawls]
    if not ids:
        return found
    for old in [k for k in progress if k.split(" ")[0] not in ids]:
        del progress[old]
    for crawl in ids:
        for kind, hosts in HOSTS.items():
            for host in hosts:
                query = {"url": f"{host}/*", "output": "json", "fl": "url"}
                place = progress.setdefault(f"{crawl} {host}", {"pages": None, "done": []})
                if place["pages"] is None and time.monotonic() < deadline:
                    answer = _get(f"/{crawl}-index", {**query, "showNumPages": "true"})
                    try:
                        place["pages"] = json.loads(answer).get("pages", 0) if answer else (0 if answer == "" else None)
                    except ValueError:
                        pass
                for page in range(place["pages"] or 0):
                    if page in place["done"] or time.monotonic() > deadline:
                        continue
                    text = _get(f"/{crawl}-index", {**query, "page": page})
                    if text is None:
                        continue
                    for line in text.splitlines():
                        try:
                            slug = slug_of(json.loads(line)["url"])
                        except (ValueError, KeyError):
                            continue
                        if slug:
                            found[kind].add(slug)
                    place["done"].append(page)
                print(f"  {crawl} {host}: {len(place['done'])} of {place['pages']} index pages read, {len(found[kind])} companies this run")
    return found
