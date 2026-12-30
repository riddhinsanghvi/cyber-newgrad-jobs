"""The agent: check the clock, read every board, judge, compare with last time, publish.

    python -m agent.run --due      say which search is waiting: full, quick or none
    python -m agent.run            full search: every known company
    python -m agent.run --quick    only companies that had a security job in the last full search
"""
import json
import os
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import discover, filters, reader, render, sources

ROOT = Path(__file__).resolve().parent.parent
JOBS, STATE, BOARDS, README = (ROOT / x for x in ("data/jobs.json", "data/state.json", "data/boards.json", "README.md"))


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def slot_due(now, slots, last_run):
    """True if the newest slot time that has passed has not had a run yet."""
    passed = []
    for day in (now, now - timedelta(days=1)):
        for slot in slots:
            hour, minute = map(int, slot.split(":"))
            at = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if at <= now:
                passed.append(at)
    return not last_run or datetime.fromisoformat(last_run) < max(passed)


def board_id(kind, c):
    return f"{kind}:{c.get('slug') or c['tenant'] + '/' + c['board']}"


def roster(companies, known, today):
    """Every company to read: the hand-picked list plus those discovered on the web (refreshed weekly)."""
    if not known.get("discovered_on") or known["discovered_on"] < (today - timedelta(days=7)).isoformat():
        found = discover.companies()
        for kind, slugs in found.items():
            before = {x.lower(): x for x in known.get(kind, [])}
            known[kind] = sorted({**{x.lower(): x for x in slugs}, **before}.values(), key=str.lower)
        if all(found.values()):
            known["discovered_on"] = today.isoformat()
    tasks = [(kind, c) for kind, group in companies.items() for c in group]
    have = {board_id(k, c).lower() for k, c in tasks}
    for kind in discover.HOSTS:
        tasks += [(kind, {"slug": x, "name": ""}) for x in known.get(kind, []) if f"{kind}:{x}".lower() not in have]
    return tasks


def collect(tasks):
    """Read the boards. Returns ({board id: postings, or None if it failed}, {boards that no longer exist})."""
    gone, refusals = set(), {}

    def one(task):
        kind, c = task
        board = board_id(kind, c)
        if refusals.get(kind, 0) >= 25:  # the platform is refusing us, so stop asking until the next run
            return board, None
        try:
            found = sources.READERS[kind](c)
            refusals[kind] = refusals.get(kind, 0) + 1 if found is None else 0
        except sources.Gone:
            gone.add(board)
            found = None
        except Exception as e:  # one odd board must not stop the others
            print(f"  {board}: {type(e).__name__}: {e}")
            found = None
        for j in found or []:
            name = c["name"] or j.get("company") or re.sub(r"[-_.]+|%20", " ", c["slug"]).strip().title()
            j.update(company=name, security_company=bool(c.get("security_company")), board=board)
        return board, found

    def in_turn(group):
        """All Workday sites share one front door, so read them one by one, in a new order each run."""
        random.shuffle(group)
        results, refused = [], 0
        for t in group:
            if refused >= 6:
                results.append((board_id(*t), None))
                continue
            results.append(one(t))
            refused = refused + 1 if results[-1][1] is None else 0
        return results

    def together(group, workers):
        with ThreadPoolExecutor(workers) as pool:
            return list(pool.map(one, group))

    # Platforms run side by side, each with its own small number of readers.
    workers = {"greenhouse": 12, "lever": 4, "ashby": 6}
    by_kind = {}
    for t in tasks:
        by_kind.setdefault(t[0], []).append(t)
    with ThreadPoolExecutor(len(by_kind) or 1) as pool:
        waiting = [pool.submit(in_turn, g) if k == "workday" else pool.submit(together, g, workers.get(k, 2))
                   for k, g in by_kind.items()]
        return dict(r for w in waiting for r in w.result()), gone


def pick(boards, cfg, readings, today):
    """Apply the rules. Returns {key: row} for every job that belongs on the list."""
    raw = {sources.job_key(j["url"]): j for found in boards.values() for j in found or []}
    chosen, why = {}, {}
    oldest = (today - timedelta(days=cfg["max_age_days"])).isoformat()
    asked = 0
    for key, j in raw.items():
        kind, reason = filters.judge(j, cfg["max_years"], cfg["include_internships"])
        if kind and j.get("posted") and j["posted"] < oldest:
            kind, reason = "", "too old"
        if not kind:
            why[reason] = why.get(reason, 0) + 1
            continue
        if reader.enabled():
            if key not in readings and asked < cfg["reader"]["max_per_run"]:
                asked += 1
                verdict = reader.read(j, cfg["reader"], cfg["max_years"])
                if verdict:
                    readings[key] = verdict
            if readings.get(key) == "reject":
                why["reader"] = why.get("reader", 0) + 1
                continue
        chosen[key] = {**j, "level": kind}
    print(f"postings read {len(raw)}, rejected {why}, asked Claude about {asked}")

    rows = {}
    for key, j in chosen.items():
        marks = filters.flags(j.get("description"))
        rows[key] = {"key": key, "company": j["company"].strip(), "title": j["title"].strip(), "location": j["location"],
                     "url": j["url"], "level": j["level"], "category": filters.category(j["title"]),
                     "stars": filters.fit(j["title"], j.get("description"), cfg["fit"]),
                     "clearance": marks["clearance"],
                     "no_sponsorship": marks["no_sponsorship"], "posted": j.get("posted") or "", "board": j["board"]}
    return rows, set(raw)


def merge(old, rows, raw_keys, boards, now, keep_days, known_boards=None, still_open=sources.workday_open):
    """Compare with last time: add what is new, close what is gone."""
    today, result = now.date().isoformat(), []
    before = {j["key"]: j for j in old}
    for key, row in rows.items():
        result.append({**row, "first_seen": before.get(key, {}).get("first_seen", now.isoformat(timespec="minutes"))})
    for key, j in before.items():
        if key in rows:
            continue
        if j.get("closed_on"):
            if j["closed_on"] >= (now.date() - timedelta(days=keep_days)).isoformat():
                result.append(j)
            continue
        if key in raw_keys:
            continue  # still posted, but it no longer passes the rules
        answered = bool(boards.get(j["board"]))
        if known_boards is not None and j["board"] not in known_boards:
            answered = True  # the company's board no longer exists
        elif answered and j["board"].startswith("workday:") and still_open(j["url"]):
            answered = False
        if not answered:
            result.append(j)  # the site did not answer, so nothing is known
            continue
        misses = j.get("misses", 0) + 1
        result.append({**j, "closed_on": today} if misses >= 2 else {**j, "misses": misses})
    return sorted(result, key=lambda j: j["key"])


def main():
    cfg = yaml.safe_load((ROOT / "config.yml").read_text())
    now = datetime.now(ZoneInfo(cfg["timezone"]))
    state = load(STATE, {})
    if "--due" in sys.argv:
        mode = "full" if slot_due(now, cfg["slots"], state.get("last_full")) else \
            "quick" if slot_due(now, cfg["quick_slots"], state.get("last_run")) else "none"
        print(f"mode={mode}")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"mode={mode}\n")
        return

    quick = "--quick" in sys.argv
    known = load(BOARDS, {})
    everything = roster(yaml.safe_load((ROOT / "companies.yml").read_text()), known, now.date())
    known_boards = {board_id(k, c) for k, c in everything}
    hot = set(known.get("hot", []))
    tasks = [t for t in everything if board_id(*t) in hot or t[0] == "amazon"] if quick else everything
    boards, gone = collect(tasks)
    answered = {b: found for b, found in boards.items() if found is not None}
    failed = sorted(b for b in boards if b not in answered and b not in gone)
    print(f"{'quick' if quick else 'full'} search: {len(tasks)} boards, {len(answered)} answered, {len(gone)} no longer exist, {len(failed)} failed")
    print("by platform:", {k: sum(b.startswith(k + ":") for b in answered) for k in sources.READERS})
    print("failed:", ", ".join(failed[:60]))
    if len(answered) < len(tasks) * 0.3:
        sys.exit("Most sites did not answer. Keeping the last good list.")

    readings = state.get("readings", {})
    rows, raw_keys = pick(boards, cfg, readings, now.date())
    old = load(JOBS, [])
    jobs = merge(old, rows, raw_keys, boards, now, cfg["keep_closed_days"], known_boards - gone)
    before = {j["key"] for j in old}
    print(f"on the list {sum(not j.get('closed_on') for j in jobs)}, added this run {len(rows.keys() - before)}")

    if not quick:
        for kind in discover.HOSTS:
            known[kind] = [x for x in known.get(kind, []) if f"{kind}:{x}" not in gone]
        known["hot"] = sorted((hot & set(failed)) | {b for b, found in answered.items() if not b.startswith(("workday:", "muse:"))
                              and any(filters.title_ok(j["title"], j["security_company"]) for j in found)})
        state["last_full"] = now.isoformat(timespec="seconds")
        state["companies"] = len(answered)
    state.update(last_run=now.isoformat(timespec="seconds"), failed_boards=failed if not quick else state.get("failed_boards", []),
                 readings=readings)
    JOBS.parent.mkdir(exist_ok=True)
    for path, data in ((JOBS, jobs), (STATE, state), (BOARDS, known)):
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    checked = f"{now:%b} {now.day}, {now:%Y at %H:%M %Z}"
    render.write(README, jobs, checked, now.date(), state.get("companies", 0))


if __name__ == "__main__":
    main()
