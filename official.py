"""Official records: changes to the Entity List, new Commerce rules on it, and Justice Department press releases about chips.

Usage: python3 official.py [DAYS]        show what the last DAYS days (default 30) would have given
"""
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse

import entity_list

DOJ = "https://www.justice.gov/api/v1/press_releases.json?"
CHIPS = re.compile(r"\bnvidia\b|\bGPUs?\b|graphics processing unit|advanced (?:computing|semiconductor|artificial intelligence|AI)\b[^.]{0,40}\b(?:chips?|servers?|items?)"
                   r"|export[- ]controlled (?:computer|server|chip|semiconductor)|semiconductors?\b[^.]{0,200}\bexport|\bexport[^.]{0,200}\bsemiconductor|integrated circuits?[^.]{0,200}\bexport|\bexport[^.]{0,200}integrated circuits?", re.I)


def one_day(day):
    """(releases, how many the API says there are). Read by day: its plain newest-first list repeats some releases and skips others."""
    stamp = int(dt.datetime.fromisoformat(day + "T00:00:00+00:00").timestamp())
    got, n, count = {}, 0, 1
    while len(got) < count and n < 12:
        q = {"parameters[date]": stamp, "pagesize": 50, "page": n, "fields": "uuid,title,date,url,body"}
        d = json.loads(entity_list.get(DOJ + urllib.parse.urlencode(q)))
        count, n = int(d["metadata"]["resultset"]["count"]), n + 1
        got.update({(r["uuid"], r["url"], r["title"]): r for r in d["results"]})  # a translation has the same uuid as the English release
        time.sleep(0.5)
        if not d["results"]:
            break
    return list(got.values()), count


def doj(since, gaps):
    """Press releases dated on or after `since` whose text matches CHIPS. Their API cannot search text, so every release is read."""
    out, read, day = {}, 0, dt.date.fromisoformat(since)
    while day <= dt.date.today():
        rows, count = one_day(str(day))
        if len(rows) < count:
            gaps.append(f"Justice Department, {day}: {len(rows)} of {count} releases read")
        read += len(rows)
        for r in rows:
            t = html.unescape(r["title"]) + ". " + " ".join(html.unescape(re.sub(r"<[^>]+>", " ", r["body"] or "")).split())
            if m := CHIPS.search(t):
                out[r["url"]] = {"day": str(day), "title": html.unescape(r["title"]), "url": r["url"], "around": t[max(0, m.start() - 300):m.end() + 400]}
        day += dt.timedelta(days=1)
    return list(out.values()), read


def check(state, gaps):
    """Findings for post_watch.py."""
    new, gone, rules = entity_list.update()
    seen = state.get("official")
    first = seen is None
    seen = seen or {"rules": [], "doj": [], "since": str(dt.date.today() - dt.timedelta(days=7))}
    for label, rows in (("added to", new), ("taken off or reworded on", gone)):
        if rows:
            yield {"title": f"{len(rows)} entries {label} the Entity List", "routine": label != "added to", "url": "https://www.ecfr.gov/current/title-15/part-744/appendix-Supplement%20No.%204%20to%20Part%20744",
                   "facts": ["A reworded entry shows up both as added and as taken off."] + ([f"30 of {len(rows)} shown; all are in entity_list.yaml's history"] if len(rows) > 30 else []),
                   "quotes": [("Entries", "\n".join(f"{e['country']}: {e['name']} ({e['added']})" for e in rows[:30]))], "save": []}
    for r in rules:
        if r["url"] not in seen["rules"]:
            seen["rules"].append(r["url"])
            yield {"title": r["title"], "url": r["url"], "facts": [f"Published {r['published']}, effective {r['effective']}"], "quotes": [("Summary", r["abstract"] or "")], "save": [(r["url"], [])]}
    got, _ = doj(seen["since"], gaps)
    for r in got:
        if r["url"] not in seen["doj"]:
            seen["doj"].append(r["url"])
            if not first or r["day"] >= seen["since"]:
                yield {"title": r["title"], "url": r["url"], "facts": [f"Justice Department, {r['day']}"], "quotes": [("Around the match", "..." + r["around"] + "...")], "save": [(r["url"], [])]}
    seen["since"] = str(dt.date.today() - dt.timedelta(days=5))  # releases are sometimes posted late
    seen["doj"], seen["rules"] = seen["doj"][-300:], seen["rules"][-100:]
    state["official"] = seen


if __name__ == "__main__":
    since = str(dt.date.today() - dt.timedelta(days=int(sys.argv[1]) if len(sys.argv) > 1 else 30))
    short = []
    got, read = doj(since, short)
    print(f"{len(got)} of {read} Justice Department releases read, since {since}")
    for r in got:
        print(r["day"], r["title"], r["url"])
    print(*short, sep="\n")
