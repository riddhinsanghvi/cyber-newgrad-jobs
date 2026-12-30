"""Find companies nobody listed by hand.

Common Crawl is a free public index of the web. Every company on Greenhouse,
Lever or Ashby has a public page such as jobs.lever.co/<company>, so listing
the pages under those hosts gives the companies.
"""
import json
import re
import time
from collections import Counter
from urllib.parse import parse_qs, urlsplit

import requests

INDEX = "https://index.commoncrawl.org"
HOSTS = {"greenhouse": ["boards.greenhouse.io", "job-boards.greenhouse.io"],
         "lever": ["jobs.lever.co"], "ashby": ["jobs.ashbyhq.com"]}
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%-]{0,80}")
NOT_A_COMPANY = {"embed", "robots.txt", "favicon.ico", "sitemap.xml", "api", "static", "assets", "_next", "users", "jobs", "search"}


def _get(path, params=None):
    for attempt in range(4):
        time.sleep(1.5 + attempt * 10)  # the index asks callers to go slowly
        try:
            r = requests.get(f"{INDEX}{path}", params=params, timeout=(15, 180),
                             headers={"User-Agent": "cyber-newgrad-jobs (+https://github.com/riddhinsanghvi/cyber-newgrad-jobs)"})
            if r.status_code == 200:
                return r.text
            print(f"  index HTTP {r.status_code} {path} {params}")
            if r.status_code in (400, 404):
                return ""
        except requests.RequestException as e:
            print(f"  index {type(e).__name__} {path} {params}")
    return ""


def slug_of(url):
    u = urlsplit(url)
    if u.path.startswith("/embed"):
        slug = (parse_qs(u.query).get("for") or [""])[0]
    else:
        slug = u.path.strip("/").split("/")[0]
    return slug if SLUG.fullmatch(slug) and slug.lower() not in NOT_A_COMPANY else ""


def companies(crawls=3, budget=1500):
    """{platform: sorted slugs} from the newest crawls, stopping after `budget` seconds."""
    started = time.monotonic()
    ids = [c["id"] for c in json.loads(_get("/collinfo.json") or "[]")][:crawls]
    found = {kind: {} for kind in HOSTS}
    for crawl in ids:
        for kind, hosts in HOSTS.items():
            for host in hosts:
                query = {"url": f"{host}/*", "output": "json", "fl": "url"}
                try:
                    pages = json.loads(_get(f"/{crawl}-index", {**query, "showNumPages": "true"}) or "{}").get("pages", 0)
                except ValueError:
                    pages = 0
                for page in range(pages):
                    if time.monotonic() - started > budget:
                        break
                    for line in _get(f"/{crawl}-index", {**query, "page": page}).splitlines():
                        try:
                            slug = slug_of(json.loads(line)["url"])
                        except (ValueError, KeyError):
                            continue
                        if slug:
                            found[kind].setdefault(slug.lower(), slug)
                print(f"  {crawl} {host}: {pages} pages, {len(found[kind])} companies so far")
    return {kind: sorted(slugs.values(), key=str.lower) for kind, slugs in found.items()}
