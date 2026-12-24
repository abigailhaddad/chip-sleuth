"""The public Chip watch issue: one Monday-Sunday week (UTC), as a Buttondown body. No issue if nothing passed public_rule.py.

Usage: python3 public_issue.py [--week MONDAY] [--to DATE] [--out FOLDER]      write the issue to files; sends nothing
       python3 public_issue.py --draft                                        last week, as a Buttondown draft plus one test copy to PREVIEW_TO
       python3 public_issue.py --send                                         last week, to the subscribers, plus the same test copy
       python3 public_issue.py --week MONDAY --test                           any week, as a draft marked [Test] plus one test copy; skips the check that every day was read

The test copy ends with post_ideas.py's section, which subscribers never get. Every edit is listed on a page in reports/issues/.

What counts is decided in public_rule.py and public_preview.py; the words are in public_text.yaml. Before an issue is made, every post in it is
read again on GitHub: a post that has the name back is left out. --draft and --send stop (exit 3) if a day of the week was not checked.
Account names are left out of the text, but a link to a post shows who wrote it.
"""
import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import difflib
import html
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml
from zoneinfo import ZoneInfo

import chipnames
import evidence
import public_preview as found
import public_rule
import said
import systems
import tracker
from common import WATCH_DIR, gh

ROOT = Path(__file__).resolve().parent
T = yaml.safe_load((ROOT / "public_text.yaml").read_text())
PAGES = ROOT / "reports/issues"
RAW = "https://raw.githubusercontent.com/abigailhaddad/chip-sleuth/main/"  # pictures in the email
SHOWN, LINES = 3, 5  # lines from one commit, and posts listed one by one under a heading; the full list is a page in PAGES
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


def steps(m, logins=()):
    """[[same?, old text, new text]] for the sentence, word by word."""
    old = found.redact(found.cut(m["before"], m["name"]), logins)
    if not m["after"]:
        return [[False, old, ""]]
    after = m["after"] if len(m["after"]) < 320 and not old.startswith("...") else found.after_cut(m["before"], m["after"], m["name"])
    a, b = (re.findall(r"\s+|[\w.]*\w|[^\w\s]", t) for t in (old, found.redact(after, logins)))
    out = []
    for tag, i, j, k, n in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        x, y, same = "".join(a[i:j]), "".join(b[k:n]), tag == "equal"
        if out and not out[-1][0] and (not same or not re.search(r"\w", x) and j < len(a) and n < len(b)):
            out[-1][1] += x  # punctuation between two changes belongs to the change
            out[-1][2] += y
        else:
            out.append([same, x, y])
    return out


def struck(m, logins=()):
    """The sentence on one line: words taken out are crossed out, words put in are bold, long unchanged stretches are shortened."""
    all_, out = steps(m, logins), []
    for i, (same, x, y) in enumerate(all_):
        if same:
            head, tail = ("" if i == 0 else x[:45]), ("" if i == len(all_) - 1 else x[-45:])
            if len(x) > len(head) + len(tail) + 15:
                x = re.sub(r"\s*\S*$", "", head) + ("… " if i == 0 else " … " if tail else "…") + re.sub(r"^\S*\s+", "", tail)
            out.append(evidence.md(x))
            continue
        lead, end = x[:len(x) - len(x.lstrip())] or y[:len(y) - len(y.lstrip())], x[len(x.rstrip()):] or y[len(y.rstrip()):]
        out.append(lead + " ".join(filter(None, [x.strip() and f"<del>{evidence.md(x.strip())}</del>", y.strip() and f"<strong>{evidence.md(y.strip())}</strong>"])) + end)
    return " ".join("".join(out).split()) + ("" if m["after"] else " " + T["sentence_deleted"])


def in_words(m, logins=()):
    """The same changes as a sentence, because many screen readers do not announce crossed-out text."""
    if not m["after"]:
        return T["sentence_deleted"].strip("()").capitalize()
    said = []
    for same, x, y in steps(m, logins):
        x, y = x.strip().strip(","), y.strip().strip(",")
        if not same and (x or y):
            said.append(evidence.md(T["changed_to" if x and y else "changed_out" if x else "changed_in"].format(old=x, new=y)))
    return "; ".join(dict.fromkeys(said))


def eastern(posts):
    """'11:01 pm to 11:16 pm on December 16, Eastern time'"""
    at = [dt.datetime.fromisoformat(p["when"].replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")) for p in (posts[0], posts[-1])]
    clock = lambda t: f"{t:%I:%M} ".lstrip("0") + ("am" if t.hour < 12 else "pm")
    return T["eastern"].format(start=clock(at[0]), end=clock(at[1]), day=day_name(at[0].date()))


def minutes(posts):
    at = sorted(dt.datetime.fromisoformat(p["when"].replace("Z", "+00:00")) for p in posts)
    return max(1, math.ceil((at[-1] - at[0]).total_seconds() / 60))


def lasted(posts):
    n = minutes(posts)
    return T["one_minute"] if n == 1 else T["minutes"].format(n=n) if n <= 90 else T["one_day"]


def number(n):
    return T["numbers"][n - 1] if n <= len(T["numbers"]) else f"{n:,}"


def some_of(key, n, **more):
    """The one-or-many wording for a count."""
    return T[key]["one" if n == 1 else "many"].format(n=f"{n:,}", **more)


def group(p):
    return {"deleted": "removed"}.get(p["match"]["kind"], p["match"]["kind"])


def bursts(posts):
    """[[posts of one account on one day that lost a name]], largest first."""
    out = collections.defaultdict(list)
    for p in posts:
        if p["burst"] and group(p) == "removed":
            out[p["who"], p["day"]].append(p)
    return sorted((sorted(v, key=lambda p: p["when"]) for v in out.values()), key=len, reverse=True)


def main_burst(posts):
    """All the bursts on the day that lost the most names."""
    days = collections.defaultdict(list)
    for b in bursts(posts):
        days[b[0]["day"]].append(b)
    return max(days.values(), key=lambda v: sum(map(len, v)), default=[])


def example(posts):
    """The easiest to read: an alternate name if there is one, then the shortest sentence."""
    return min(posts, key=lambda p: (not set(p["match"]["name"]) & set(chipnames.WATCH), len(p["match"]["before"]), p["url"]))


def table(rows):
    cell = lambda t, x: f'<{t}{" scope=col" if t == "th" else ""} style="vertical-align:top;text-align:left;padding:4px 14px 4px 0;border-bottom:1px solid #ddd">{x}</{t}>'
    return "<table>" + "".join("<tr>" + "".join(cell("td" if i else "th", x) for x in r) + "</tr>" for i, r in enumerate([T["table"], *rows])) + "</table>"


def gather(lo, hi):
    """(posts, urls no longer online, commits, notes)"""
    rows = [r for r in found.load() if str(lo) <= r["edited"][:10] <= str(hi)]
    posts = [{"who": who, "day": day, "burst": burst, "url": url, "names": names, "match": m, "when": when, "author": author}
             for who, day, burst, url, (names, m, when, author) in found.items(found.matches(rows))]
    posts, offline, notes = recheck(posts)
    return posts, offline, found.commits(str(lo), str(hi)), notes


def commit_link(c):
    return anchor(f"https://github.com/{c['repo']}/commit/{c['sha']}", f"{c['repo'].split('/')[1]}, " + T["commit"].format(sha=c["sha"][:8]))


def commit_names(c):
    """Every alternate name the commit took out on balance, and any other name in the lines shown."""
    return {n for x in c["matches"] + c["dropped"] for n in x["name"]} | set(c.get("gone", []))


def dropped(c):
    k, folders = len(c["dropped"]), len({Path(d["path"]).parent for d in c["dropped"]})
    return [T["dropped_one" if k == 1 else "dropped_many"].format(n=k, folders=some_of("folders", folders), names=listed({n for d in c["dropped"] for n in d["name"]}, " or "))] if k else []


def said_in_code(names, lo, hi):
    """How many public repositories explain the most explained name in this issue, and any line first found this week."""
    rows = said.load()
    count = {n: len(said.agree(n, rows)) for n in set(names) & set(chipnames.MAPPING)}
    if not count or not max(count.values()):
        return []
    name = max(sorted(count), key=count.get)
    text = T["said"]["one" if count[name] == 1 else "many"].format(n=number(count[name]), name=name, chip=chipnames.MAPPING[name])
    against = len(said.disagree(name, rows))
    text += ". " + T["said"]["against"]["one" if against == 1 else "many"].format(n=number(against).capitalize()) if against else ""
    out = [f"{text}. {anchor(evidence.REPO_FILES + 'reports/said_in_code/README.md', T['said']['link'])}."]
    new = {r["repo"]: r for r in rows if not r["first"] and not r["denies"] and str(lo) <= r["seen"] <= str(hi)}
    return out + [T["said"]["new"].format(link=anchor(r["url"], r["repo"]), line=evidence.md(r["line"][:200] + ("…" if len(r["line"]) > 200 else ""))) for r in list(new.values())[:SHOWN]]


def ran_on(names, lo, hi):
    """Which Linux the computers ran, in public issues naming this kind of alternate name, and any such issue posted this week."""
    rows, t = [r for r in systems.load() if r["chip"] in chipnames.MAPPING], T["systems"]
    kinds = {n[:3] for n in names if n in chipnames.MAPPING}
    best = max(sorted(kinds), key=lambda k: len({r["url"] for r in rows if r["chip"][:3] == k}), default=None)
    some = [r for r in rows if r["chip"][:3] == best]
    count = systems.tally(some, {r["chip"] for r in some})
    out = []
    if count and count.most_common(1)[0][0] != systems.OTHER and (total := sum(count.values())) >= 5:
        where, k = count.most_common(1)[0]
        used = {r["url"] for r in some}
        rest = [r for r in rows if r["url"] not in used]
        more = systems.tally(rest, {r["chip"] for r in rest})
        others = t["others_some" if more[where] else "others_none"].format(n=sum(more.values()), k=more[where], names=listed({r["chip"] for r in rest}, " or "), system=where) if sum(more.values()) > 1 else ""
        out.append(t["all" if k == total else "most"].format(n=total, k=k, accounts=len({r["account"] for r in some}), names=listed({r["chip"] for r in some}, " or "), system=where + systems.note(where), others=others) + f" {anchor(evidence.REPO_FILES + 'reports/systems/README.md', t['link'])}.")
    new = {r["url"]: r for r in rows if str(lo) <= r["created"] <= str(hi) and systems.system(r["version"]) != systems.OTHER}
    return out + [t["new"].format(link=anchor(u, short(u)), name=r["chip"], system=systems.system(r["version"])) for u, r in list(new.items())[:SHOWN]]


def by_author(posts):
    k, n = sum(p["who"] == p["author"] for p in posts), len(posts)
    t = T["by_author"]
    return [t["one"] if n == 1 else t["all"].format(n=n) if k == n else t["some"].format(k=k, n=n)] if k else []


def around(posts, files):
    """What the network says about this issue: {"commits": {sha: [lines]}, "machines": [paragraphs]}. See context.py."""
    import context
    commits, out, t = {}, [], T["machines"]
    for c in files:
        some = commits.setdefault(c["sha"], [])
        if why := context.reason(c):
            some.append(T["reason"].format(link=anchor(why[2], T["pull"]), sentence=evidence.md(why[0])))
        if k := context.kept(c):
            some.append(T["kept"].format(n=f"{k[0]:,}", gone=k[1], names=listed({n for d in c["dropped"] for n in d["name"]}, " or "), kept=listed(k[2]), folder=evidence.md(k[3])))
    for platform, found_ in context.machines(posts, files).items():
        d = context.MACHINES[platform]
        for kind, x, machine in found_[:LINES]:
            if kind == "commit":
                out.append(t["commit"].format(link=commit_link(x), machine=evidence.md(machine)))
                continue
            old = x["match"]["name"]
            line = t["swapped" if group(x) == "swapped" and x["who"] == x["author"] else "removed"].format(
                link=anchor(x["url"], short(x["url"])), machine=evidence.md(machine), day=day_name(x["day"]), old=listed(old), new=listed({chipnames.MAPPING.get(n, n) for n in old}))
            have, n = context.domains(x["url"], d["domains"])
            line += "".join(" " + t["domain_all" if k == n else "domain"].format(k=k, n=n, domain=w) for w, k in have.items())
            if copy := context.archived(x["url"], x["when"], old[0]):
                line += f" {anchor(copy, t['before'])}."
            out.append(line)
        out.append(d["about"].strip())
    return {"commits": commits, "machines": out}


def explained(names, projects):
    """What the names and projects in this issue are, in one or two short paragraphs."""
    names = set(names)
    chips = {n for n in names if n not in chipnames.WATCH} | {chipnames.MAPPING[n] for n in names if n in chipnames.MAPPING}
    said = [T["generation"]["one" if len(some) == 1 else "many"].format(chips=listed(some), generation=g) for g, all_ in chipnames.GENERATIONS.items() if (some := chips & set(all_))]
    stands = collections.defaultdict(list)
    for n in names & set(chipnames.MAPPING):
        stands[chipnames.MAPPING[n]].append(n)
    said += [T["pair"]["one" if len(some) == 1 else "many"].format(names=listed(some), chip=chip) for chip, some in sorted(stands.items())]
    said += [T["unknown"].format(name=n) for n in sorted(names & set(chipnames.UNEXPLAINED))]
    about = [T["project"].format(project=evidence.md(p), about=T["projects"][p]) for p in sorted(projects) if p in T["projects"]]
    return [". ".join(x) + "." for x in (said, about) if x]


def full_list(lo, hi, posts, offline, files, more=None):
    """Every edit in the issue, before and after, as a page in this repository."""
    out = [f"# {T['page_title'].format(week=week_name(lo, hi))}", T["page_lead"].format(what=listed([some_of("count_" + k, len(v)) for k, v in (("posts", posts), ("files", files)) if v]))]
    for kind in ("removed", "swapped", "history"):
        some = sorted((p for p in posts if group(p) == kind), key=lambda p: (p["when"], p["url"]))
        if some:
            out.append(f"## {T['heading'][kind]} ({len(some)})")
        for p in some:
            out += one(p, offline)
    if files:
        out.append(f"## {T['heading']['files']}")
    for c in files:
        out.append(T["item"].format(link=commit_link(c), day=day_name(c["date"]), what=T["did"]["removed"].format(names=listed(commit_names(c)))))
        for m in c["matches"]:
            out += [evidence.md(m["path"]) + ":", quoted(m)]
        out += dropped(c) + (more or {"commits": {}})["commits"].get(c["sha"], [])
    if more and more["machines"]:
        out += [f"## {T['machines']['heading']}", *more["machines"]]
    return "\n\n".join(out + ["---", T["footer"].format(repos=len(tracker.REPOS)), T["source"]]) + "\n"


def write(lo, hi, posts, offline, files, odd=None, trend=None, more=None):
    """(subject, body) of the email. odd and trend come from post_ideas.py: (heading, text, link or None, picture path, what the picture shows)."""
    page = f"{evidence.REPO_FILES}{PAGES.relative_to(ROOT)}/{lo}.md"
    kinds = {k: [p for p in posts if group(p) == k] for k in ("removed", "swapped", "history")}
    big = main_burst(posts)
    first = sorted((p for b in big for p in b), key=lambda p: p["when"])
    left = {k: len(v) - (len(first) if k == "removed" else 0) for k, v in kinds.items()}
    lead = [some_of("lead_burst", len(big), day=day_name(first[0]["day"]), posts=f"{len(first):,}", who=number(len(big)), start=first[0]["when"][11:16], end=first[-1]["when"][11:16], eastern=eastern(first)), *by_author(first)] if big else []
    if files:
        lead.append(some_of("lead_files", len(files), repos=listed({c["repo"].split("/")[1] for c in files}), day=day_name(files[0]["date"]),
                            names=listed(commit_names(files[0])), title=evidence.md(files[0]["subject"]), changed=f"{files[0]['changed']:,}"))
    for k in ("removed", "swapped", "history"):
        if left[k]:
            lead.append(some_of("lead_" + k, left[k], other=T["other"] if lead else ""))
    top = "burst" if big else "files" if files else next(k for k in ("removed", "swapped", "history") if left[k])
    subject = (T["subject"]["burst"].format(n=f"{len(first):,}", time=lasted(first)) if big else T["subject"]["files"].format(repos=listed({c["repo"].split("/")[1] for c in files})) if files
               else some_of_subject(top, left[top]))
    more = more or {"commits": {}, "machines": []}  # from around()
    out = [T["week"].format(week=week_name(lo, hi)), " ".join(lead)]
    alone = len(posts) + len(files) < 3  # one or two items need no headings

    def heading(kind, n):
        return [] if alone else [f"## {T['heading'][kind]}: {some_of('count_' + ('files' if kind == 'files' else 'posts'), n)}"]
    every = [n for p in posts for n in p["names"]] + [n for c in files for n in commit_names(c)]
    out += explained(every, {p["url"].split("/")[4] for p in posts if group(p) != "swapped"} | {c["repo"].split("/")[1] for c in files})  # the swaps table explains its own projects
    out += said_in_code(every, lo, hi)
    out += ran_on(every, lo, hi)
    if files:
        out += heading("files", len(files))
        for c in files:
            out.append(f"**{commit_link(c)}**, {day_name(c['date'])}")
            out += [f"{evidence.md(m['path'])}<br>{struck(m)}<br>{in_words(m)}." for m in c["matches"][:SHOWN]]
            if len(c["matches"]) > SHOWN:
                out.append(T["lines_shown"].format(shown=SHOWN, n=len(c["matches"])))
            out += dropped(c) + more["commits"].get(c["sha"], [])
    if kinds["removed"]:
        out += heading("removed", len(kinds["removed"]))
        for b in bursts(posts):
            p = example(b)
            repos = evidence.md(listed({x["url"].split("/")[4] for x in b}))
            out.append(f"**{T['burst'].format(n=len(b), repos=repos, time=lasted(b), day=day_name(b[0]['day']))}**<br>{struck(p['match'], (p['who'], p['author']))}<br>"
                       + T["example"].format(changes=in_words(p["match"], (p["who"], p["author"])), link=anchor(p["url"], short(p["url"]))))
        alone_posts = [p for p in kinds["removed"] if not p["burst"]]
        for p in alone_posts[:LINES]:
            out.append(f"**{anchor(p['url'], short(p['url']))}**, {day_name(p['day'])}<br>{struck(p['match'], (p['who'], p['author']))}<br>{in_words(p['match'], (p['who'], p['author']))}." + (f"<br>{T['offline']}" if p["url"] in offline else ""))
        if len(alone_posts) > LINES:
            out.append(T["posts_shown"].format(shown=LINES, n=len(alone_posts)))
    if kinds["swapped"]:
        out += heading("swapped", len(kinds["swapped"]))
        repos = collections.defaultdict(list)
        for p in sorted(kinds["swapped"], key=lambda p: p["when"]):
            repos[p["url"].split("/")[4]].append(p)
        rows = []
        for repo, some in sorted(repos.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            was = sorted({n for p in some for n in p["match"]["name"]})
            links = ", ".join(anchor(p["url"], short(p["url"]).split(" ")[1]) for p in some) if len(some) <= 4 else anchor(page, some_of("count_posts", len(some)))
            about = T["projects"].get(repo)
            rows.append([evidence.md(repo) + (f'<br><span style="color:#666;font-size:13px">{about}</span>' if about else ""), links, ", ".join(was), ", ".join(dict.fromkeys(chipnames.MAPPING[n] for n in was))])
        out += [table(rows)] + by_author(kinds["swapped"])
    if kinds["history"]:
        out += heading("history", len(kinds["history"]))
        for p in kinds["history"][:LINES]:
            m = p["match"]
            out.append(f"**{anchor(p['url'], short(p['url']))}**, {day_name(p['day'])}<br>" + T["history_short"].format(deleted=m["deleted"], versions=m["versions"], names=listed(p["names"])))
        if len(kinds["history"]) > LINES:
            out.append(T["posts_shown"].format(shown=LINES, n=len(kinds["history"])))
    if more["machines"]:
        out += [f"## {T['machines']['heading']}", *more["machines"]]
    out += [f"**{anchor(page, T['see_all'])}**"]
    for extra in filter(None, (odd, trend)):
        title, text, link, path, shows = extra
        out += [f"## {title}", text + (f" {link}" if link else ""), f'<img src="{RAW}{path.relative_to(ROOT)}" alt="{html.escape(shows)}" style="width:100%;max-width:600px;border:1px solid #ddd">']
    out += ["---", T["tips"], T["footer"].format(repos=len(tracker.REPOS)), T["source"]]
    return subject, "\n\n".join(out)


def some_of_subject(kind, n):
    return T["subject"][kind]["one" if n == 1 else "many"].format(n=f"{n:,}")


def build(lo, hi):
    """(subject, body, notes), or (None, None, notes) if there is nothing to report."""
    posts, offline, files, notes = gather(lo, hi)
    return (*write(lo, hi, posts, offline, files), notes) if posts or files else (None, None, notes)


def publish(lo):
    """On GitHub, push the page and screenshots before any email links to them. Raises if that fails."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, check=True)
    git("config", "user.name", "github-actions")
    git("config", "user.email", "github-actions@users.noreply.github.com")
    git("add", str(PAGES))
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode:
        git("commit", "-qm", f"Chip watch, week of {lo}")
        git("pull", "-q", "--rebase")
        git("push", "-q")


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
    read = state.get("files", {})
    if read.get("day", "") <= str(hi):
        out.append(f"files in the repos were last checked on {read.get('day')}")
    out += [f"files: {x}" for x in read.get("unread", [])]  # tried again every day, so only the last run counts
    out += [f"files, {g['day']}: {g['what']}" for g in state.get("file_gaps", []) if str(lo) < g["day"] <= str(hi + dt.timedelta(days=1))]  # never read again: check by hand, then delete it from state.json
    out += [f"files: {r} has no starting commit" for r in tracker.REPOS if r not in state.get("heads", {})]
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--week", type=dt.date.fromisoformat)
    a.add_argument("--to", type=dt.date.fromisoformat)
    a.add_argument("--out", type=Path, default=ROOT / "data/public_rule")
    a.add_argument("--draft", action="store_true")
    a.add_argument("--send", action="store_true")
    a.add_argument("--test", action="store_true")
    a = a.parse_args()
    today = dt.datetime.now(dt.timezone.utc).date()
    lo = a.week or today - dt.timedelta(days=today.weekday() + 7)
    hi = a.to or lo + dt.timedelta(days=6)
    if lo.weekday() or not lo <= hi <= lo + dt.timedelta(days=6):
        sys.exit("--week must be a Monday, and --to a day in that week")
    live = a.draft or a.send or a.test
    if live and not a.test:
        found.SOURCES = CLOUD_ONLY
        runs = [json.loads(x) for x in (ROOT / "reports/runs.jsonl").read_text().splitlines()] if (ROOT / "reports/runs.jsonl").exists() else []
        state = json.loads((WATCH_DIR / "state.json").read_text()) if (WATCH_DIR / "state.json").exists() else {}
        problems = unchecked(lo, hi, state, runs)
        if problems:
            print("HELD:", *problems, sep="\n  ", file=sys.stderr)
            sys.exit(3)
    posts, offline, files, notes = gather(lo, hi)
    print(*notes, sep="\n", file=sys.stderr)
    if not posts and not files:
        print(f"nothing to report for {week_name(lo, hi)}, so no issue")
        return
    import post_ideas
    odd = post_ideas.odd_finds(posts, files)
    more = around(posts, files)
    subject, body = write(lo, hi, posts, offline, files, post_ideas.odd_one(lo, odd), post_ideas.trend(lo, posts, files), more)
    PAGES.mkdir(parents=True, exist_ok=True)
    (PAGES / f"{lo}.md").write_text(full_list(lo, hi, posts, offline, files, more))
    mine = post_ideas.section(lo, hi, posts, files, odd)
    if not live:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / f"issue-{lo}.md").write_text(f"Subject: {subject}\n\n{body}\n")
        (a.out / f"mine-{lo}.md").write_text(mine + "\n")
        print(a.out / f"issue-{lo}.md", a.out / f"mine-{lo}.md", PAGES / f"{lo}.md")
        return
    publish(lo)
    import topic_mail
    # her copy: the issue, then the post ideas. An edition ending in -example can never be sent to subscribers.
    got = topic_mail.send(evidence.TAG, ("[Test] " if a.test else "") + subject, body + "\n\n" + mine, f"{'test-' if a.test else ''}public-{lo}-example", mode="draft",
                          preview_to=[os.environ["PREVIEW_TO"].strip()])
    print("Buttondown:", got["action"], got["status"])
    if a.send:
        got = topic_mail.send(evidence.TAG, subject, body, f"public-{lo}", mode="send")
        print("Buttondown:", got["action"], got["status"])


if __name__ == "__main__":
    main()
