"""The public Chip watch issue: one Monday-Sunday week (UTC), as a Buttondown body. No issue if nothing passed public_rule.py.

Usage: python3 public_issue.py [--week MONDAY] [--to DATE] [--out FOLDER]      write the issue to files; sends nothing
       python3 public_issue.py --draft                                        last week, as a Buttondown draft plus one test copy to PREVIEW_TO
       python3 public_issue.py --send                                         last week, to the subscribers

What counts is decided in public_rule.py and public_preview.py; the words are in public_text.yaml. Before an issue is made, every post in it is
read again on GitHub: a post that has the name back is left out. --draft and --send stop (exit 3) if a day of the week was not checked.
Account names are left out of the text, but a link to a post shows who wrote it.
"""
import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path

import yaml

import chipnames
import evidence
import public_preview as found
import public_rule
import tracker
from common import WATCH_DIR, gh

ROOT = Path(__file__).resolve().parent
T = yaml.safe_load((ROOT / "public_text.yaml").read_text())
SHOWN = 3  # examples from one account's burst, and lines from one commit
CLOUD_ONLY = ["reports/removals/*.jsonl.gz"]


def day_name(d):
    d = dt.date.fromisoformat(str(d)[:10])
    return f"{d:%B} {d.day}"


def week_name(lo, hi):
    return f"{day_name(lo)}–{hi.day if lo.month == hi.month else day_name(hi)}, {hi.year}"


def listed(names, word=" and "):
    names = sorted(names)
    return word.join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def body_now(url):
    """(text, error) of a post as it is on GitHub now."""
    repo, tail = "/".join(url.split("/")[3:5]), url.split("#")[-1] if "#" in url else ""
    number = re.search(r"\d+$", tail or url)[0]
    path = "pulls/comments" if tail.startswith("discussion_r") else "issues/comments" if tail else "issues"
    d, _, err = gh(f"repos/{repo}/{path}/{number}")
    return (d or {}).get("body") or "", err


def recheck(posts):
    """Drop posts that have the name back. Returns (posts, urls no longer online, notes)."""
    with cf.ThreadPoolExecutor(6) as pool:
        now = dict(zip([p["url"] for p in posts], pool.map(body_now, [p["url"] for p in posts])))
    odd = [f"{u}: {err}" for u, (_, err) in now.items() if err not in (None, "404", "410")]
    if odd:
        raise RuntimeError("could not re-read: " + "; ".join(odd[:5]))
    back = {p["url"] for p in posts if any(public_rule.loose(n, now[p["url"]][0]) for n in p["names"])}
    return [p for p in posts if p["url"] not in back], {u for u, (_, err) in now.items() if err}, [f"left out, name is back: {u}" for u in sorted(back)]


def marked(text, names):
    """Buttondown-safe text with the chip names in bold."""
    if not names:
        return evidence.md(text)
    parts = re.split("(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + ")", text)
    return "".join(f"<strong>{evidence.md(p)}</strong>" if i % 2 else evidence.md(p) for i, p in enumerate(parts))


def short(url):
    owner, repo, kind, rest = url.split("/")[3:7]
    return f"{repo} #{re.match(r'[0-9]+', rest)[0]}" + (" (comment)" if "#" in rest else "")


def anchor(url, text):
    return f'<a href="{html.escape(url)}">{evidence.md(text)}</a>'


def quoted(m, logins=()):
    """The sentence before and after, cut at the same place."""
    old, new = m["before"], m["after"]
    after = T["sentence_deleted"] if not new else new if len(new) < 320 and not found.cut(old, m["name"]).startswith("...") else found.after_cut(old, new, m["name"])
    return (f"> <strong>{T['before']}:</strong> {marked(found.redact(found.cut(old, m['name']), logins), m['name'])}\n>\n"
            f"> <strong>{T['after']}:</strong> {marked(found.redact(after, logins), m.get('to'))}")


def what(posts):
    """What happened to the names, over one or more posts."""
    out = []
    for kind in ("removed", "swapped", "deleted", "history"):
        some = [p for p in posts if p["match"]["kind"] == kind]
        if kind == "swapped" and some:
            pairs = {(n, chipnames.MAPPING[n]) for p in some for n in p["match"]["name"]}
            out.append(T["did"][kind].format(pairs=listed(T["swap"].format(name=n, chip=c) for n, c in pairs)))
        elif some:
            out.append(T["did"][kind].format(names=listed({n for p in some for n in p["names"]})))
    return " ".join(out)


def one(p, offline):
    m, logins = p["match"], (p["who"], p["author"])
    out = [T["item"].format(link=anchor(p["url"], short(p["url"])), day=day_name(p["day"]), what=what([p]))]
    if m["kind"] == "history":
        out.append(T["history_one" if m["deleted"] == 1 else "history_many"].format(deleted=m["deleted"], versions=m["versions"], shown=day_name(m["shown_in"])))
        out.append("> " + marked(found.redact(found.cut(m["before"], m["name"]), logins), m["name"]))
    else:
        out.append(quoted(m, logins))
    return out + ([T["offline"]] if p["url"] in offline else [])


def build(lo, hi):
    """(subject, body, notes), or (None, None, notes) if there is nothing to report."""
    rows = [r for r in found.load() if str(lo) <= r["edited"][:10] <= str(hi)]
    posts = [{"who": who, "day": day, "burst": burst, "url": url, "names": names, "match": m, "when": when, "author": author}
             for who, day, burst, url, (names, m, when, author) in found.items(found.matches(rows))]
    posts, offline, notes = recheck(posts)
    files = found.commits(str(lo), str(hi))
    if not posts and not files:
        return None, None, notes
    out = [T["lead"] + (" " + T["lead_history"] if any(p["match"]["kind"] == "history" for p in posts) else "")]
    used = {n for p in posts for n in p["names"]} | {n for c in files for x in c["matches"] + c["dropped"] for n in x["name"]}
    if used & set(chipnames.WATCH):
        names = [T["pair"].format(name=n, chip=chipnames.MAPPING[n]) if n in chipnames.MAPPING else T["unknown"].format(name=n)
                 for n in sorted(used & set(chipnames.WATCH))]
        out.append(T["alternate"].format(names="; ".join(names)))

    groups = collections.defaultdict(list)
    for p in posts:
        if p["burst"]:
            groups[p["who"], p["day"]].append(p)
    if groups:
        out.append(f"## {T['heading']['burst']}")
    for (_, day), some in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        some.sort(key=lambda p: p["when"])
        repos = collections.Counter(p["url"].split("/")[4] for p in some)
        out.append(T["burst"].format(day=day_name(day), start=some[0]["when"][11:16], end=some[-1]["when"][11:16], n=len(some),
                                     repos=evidence.md(listed(repos)), what=what(some)))
        out.append(T["burst_shown"].format(shown=min(SHOWN, len(some)), n=len(some)))
        # examples with an alternate name first, then the shortest: the easiest to read
        some.sort(key=lambda p: (not set(p["match"]["name"]) & set(chipnames.WATCH), len(p["match"]["before"])))
        for p in some[:SHOWN]:
            out += [anchor(p["url"], short(p["url"])), quoted(p["match"], (p["who"], p["author"])) if p["match"]["kind"] != "history" else one(p, offline)[1]]
    for kind in ("swapped", "removed", "history"):
        some = sorted((p for p in posts if not p["burst"] and (p["match"]["kind"] == kind or kind == "removed" and p["match"]["kind"] == "deleted")), key=lambda p: p["when"])
        if some:
            out.append(f"## {T['heading'][kind]}")
        for p in some:
            out += one(p, offline)
    if files:
        out.append(f"## {T['heading']['files']}")
    for c in files:
        link = anchor(f"https://github.com/{c['repo']}/commit/{c['sha']}", f"{c['repo'].split('/')[1]}, " + T["commit"].format(sha=c["sha"][:8]))
        out.append(T["item"].format(link=link, day=day_name(c["date"]), what=what([{"match": m, "names": m["name"]} for m in c["matches"]])))
        for m in c["matches"][:SHOWN]:
            out += [evidence.md(m["path"]) + ":", quoted(m)]
        if len(c["matches"]) > SHOWN:
            out.append(T["lines_shown"].format(shown=SHOWN, n=len(c["matches"])))
        if c["dropped"]:
            k = len(c["dropped"])
            out.append(T["dropped_one" if k == 1 else "dropped_many"].format(n=k, names=listed({n for d in c["dropped"] for n in d["name"]}, " or ")))
    out += ["---", T["footer"].format(repos=len(tracker.REPOS))]
    return T["subject"].format(week=week_name(lo, hi)), "\n\n".join(out), notes


def unchecked(lo, hi, state, runs):
    """Why the week cannot be called complete. The run on a day covers that day so far and the day before."""
    out = []
    days = [lo + dt.timedelta(days=n) for n in range(1, (hi - lo).days + 2)]
    for d in map(str, days):
        ran = [r for r in runs if r["day"] == d]
        if not ran:
            out.append(f"no daily run recorded on {d}")
        elif min(sum("NOT CHECKED" in g for g in r["gaps"]) for r in ran):
            out.append(f"{d}: " + "; ".join(g for g in ran[-1]["gaps"] if "NOT CHECKED" in g)[:300])
    if state.get("day", "") <= str(hi):
        out.append(f"files in the repos were last checked on {state.get('day')}")
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--week", type=dt.date.fromisoformat)
    a.add_argument("--to", type=dt.date.fromisoformat)
    a.add_argument("--out", type=Path, default=ROOT / "data/public_rule")
    a.add_argument("--draft", action="store_true")
    a.add_argument("--send", action="store_true")
    a = a.parse_args()
    today = dt.datetime.now(dt.timezone.utc).date()
    lo = a.week or today - dt.timedelta(days=today.weekday() + 7)
    hi = a.to or lo + dt.timedelta(days=6)
    if lo.weekday() or not lo <= hi <= lo + dt.timedelta(days=6):
        sys.exit("--week must be a Monday, and --to a day in that week")
    live = a.draft or a.send
    if live:
        found.SOURCES = CLOUD_ONLY
        runs = [json.loads(x) for x in (ROOT / "reports/runs.jsonl").read_text().splitlines()] if (ROOT / "reports/runs.jsonl").exists() else []
        state = json.loads((WATCH_DIR / "state.json").read_text()) if (WATCH_DIR / "state.json").exists() else {}
        problems = unchecked(lo, hi, state, runs)
        if problems:
            print("HELD:", *problems, sep="\n  ", file=sys.stderr)
            sys.exit(3)
    subject, body, notes = build(lo, hi)
    print(*notes, sep="\n", file=sys.stderr)
    if not body:
        print(f"nothing to report for {week_name(lo, hi)}, so no issue")
        return
    if not live:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / f"issue-{lo}.md").write_text(f"Subject: {subject}\n\n{body}\n")
        print(a.out / f"issue-{lo}.md")
        return
    import topic_mail
    if a.send:
        got = topic_mail.send(evidence.TAG, subject, body, f"public-{lo}", mode="send")
    else:
        got = topic_mail.send(evidence.TAG, subject, body, f"public-{lo}-example", mode="draft", preview_to=[os.environ["PREVIEW_TO"].strip()])
    print("Buttondown:", got["action"], got["status"])


if __name__ == "__main__":
    main()
