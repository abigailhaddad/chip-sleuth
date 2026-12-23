"""When did each alternate GPU name first appear on GitHub, and how often since? Issues and pull requests, by the month they were opened.

Usage: python3 first_seen.py        Writes data/first_seen/{first.json,months.csv}

Counts posts whose title or opening text says "NVIDIA <name>" today. Text that was edited out, comments and code are not counted, and GitHub's
search can miss posts, so these are low counts. The month is when the post was opened; the name could have been added later.
"""
import csv
import datetime as dt
import json
import sys
import time
from urllib.parse import quote

import chipnames
from common import DATA, gh

OUT = DATA / "first_seen"


def search(q, n=1, order="asc"):
    d, _, err = gh(f"search/issues?q={quote(q)}&sort=created&order={order}&per_page={n}")
    time.sleep(2.2)  # 30 searches a minute
    if err or d.get("incomplete_results"):
        raise RuntimeError(f"{q}: {err or 'incomplete'}")
    return d


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    first, rows, today = {}, [], dt.date.today()
    for n in chipnames.WATCH:
        d = search(f'"NVIDIA {n}" in:title,body', 5)
        first[n] = {"total": d["total_count"], "earliest": [(i["created_at"], i["html_url"], i["title"]) for i in d["items"]]}
        print(n, d["total_count"], first[n]["earliest"][:2], flush=True)
    (OUT / "first.json").write_text(json.dumps(first, indent=1))
    for n, f in first.items():
        if not f["total"]:
            continue
        m, got = dt.date.fromisoformat(f["earliest"][0][0][:10]).replace(day=1), 0
        while m <= today:
            nxt = (m + dt.timedelta(days=32)).replace(day=1)
            c = search(f'"NVIDIA {n}" in:title,body created:{m}..{nxt - dt.timedelta(days=1)}')["total_count"]
            rows.append({"name": n, "month": f"{m:%Y-%m}", "posts": c})
            got, m = got + c, nxt
        print(n, "months add to", got, "of", f["total"], flush=True)
    with open(OUT / "months.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["name", "month", "posts"])
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
