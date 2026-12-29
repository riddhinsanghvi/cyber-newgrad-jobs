"""The agent: check the clock, read every board, judge, compare with last time, publish.

    python -m agent.run --due    say whether a morning or evening slot is waiting
    python -m agent.run          do a full search now
"""
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import filters, reader, render, sources

ROOT = Path(__file__).resolve().parent.parent
JOBS, STATE, README = ROOT / "data/jobs.json", ROOT / "data/state.json", ROOT / "README.md"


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


def collect(companies):
    """Read all boards at once. Returns {board id: postings, or None if the board failed}."""
    tasks = [(kind, c) for kind, group in companies.items() for c in group]

    def one(task):
        kind, c = task
        board = f"{kind}:{c.get('slug') or c['tenant'] + '/' + c['board']}"
        try:
            found = sources.READERS[kind](c)
        except Exception as e:  # one odd board must not stop the others
            print(f"  {board}: {type(e).__name__}: {e}")
            found = None
        for j in found or []:
            j.update(company=c["name"], security_company=bool(c.get("security_company")), board=board)
        return board, found

    def workday_in_turn():
        """All Workday sites share one front door, so read them one by one, in a new order each run."""
        slow, results, refused = [t for t in tasks if t[0] == "workday"], [], 0
        random.shuffle(slow)
        for t in slow:
            if refused >= 6:  # it is refusing everyone, so stop asking until the next run
                results.append((f"workday:{t[1]['tenant']}/{t[1]['board']}", None))
                continue
            results.append(one(t))
            refused = refused + 1 if results[-1][1] is None else 0
        return results

    with ThreadPoolExecutor(12) as pool:
        slow = pool.submit(workday_in_turn)
        fast = list(pool.map(one, [t for t in tasks if t[0] != "workday"]))
        return dict(fast + slow.result())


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


def merge(old, rows, raw_keys, boards, now, keep_days, still_open=sources.workday_open):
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
        if j["board"] not in boards:
            answered = True  # the company was removed from companies.yml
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
        line = f"due={str(slot_due(now, cfg['slots'], state.get('last_run'))).lower()}"
        print(line)
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(line + "\n")
        return

    boards = collect(yaml.safe_load((ROOT / "companies.yml").read_text()))
    failed = sorted(b for b, found in boards.items() if found is None)
    print(f"boards answered {len(boards) - len(failed)} of {len(boards)}")
    print("no answer:", ", ".join(failed))
    if len(failed) > len(boards) / 2:
        sys.exit("Most sites did not answer. Keeping the last good list.")

    readings = state.get("readings", {})
    rows, raw_keys = pick(boards, cfg, readings, now.date())
    old = load(JOBS, [])
    jobs = merge(old, rows, raw_keys, boards, now, cfg["keep_closed_days"])
    known = {j["key"] for j in old}
    print(f"on the list {sum(not j.get('closed_on') for j in jobs)}, added this run {len(rows.keys() - known)}")

    JOBS.parent.mkdir(exist_ok=True)
    JOBS.write_text(json.dumps(jobs, indent=1, ensure_ascii=False) + "\n")
    STATE.write_text(json.dumps({"last_run": now.isoformat(timespec="seconds"), "failed_boards": failed,
                                 "readings": {k: v for k, v in readings.items() if k in raw_keys}}, indent=1) + "\n")
    render.write(README, jobs, f"{now:%b} {now.day}, {now:%Y at %H:%M %Z}", now.date())


if __name__ == "__main__":
    main()
