"""Daily run: record new name removals, vanished repos and rewritten history, then report.

Usage: python3 monitor.py [--digest] [--no-issue]

State lives in reports/ and is committed by the workflow. An alert issue is opened when one
account loses names from ALERT or more posts, or a watched repo starts returning 404.
A digest of the last 7 days is opened on Mondays, or with --digest.
"""
import re
import csv
import datetime as dt
import gzip
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import arxiv
import find_papers
import paper_watch
import report
import rewritten
import tracker
from common import ENV, gh

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "reports"
ALERT = 5
BOTS = {"coderabbitai", "github-actions", "claude", "gemini-code-assist"}


def read(day, kind):
    path = OUT / kind / f"{day}.jsonl.gz"
    if not path.exists():
        return []
    with gzip.open(path, "rt") as f:
        return [json.loads(line) for line in f]


def write(day, kind, rows):
    (OUT / kind).mkdir(parents=True, exist_ok=True)
    if rows:
        with gzip.open(OUT / kind / f"{day}.jsonl.gz", "wt") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))


def lines(path):
    return set(path.read_text().split()) if path.exists() else set()


def name_removals(days, since, seen, notes, deleted=None):
    for repo in filter(None, (tracker.current(r, notes) for r in tracker.REPOS)):
        try:
            ids = sorted({i for day in days for i in tracker.edited_posts(repo, day, notes)})
            for hit in tracker.removals(ids, since, deleted):
                key = f"{hit['url']}|{hit['edited']}"
                if key not in seen and hit["author"] not in BOTS:
                    seen.add(key)
                    yield hit
        except RuntimeError as err:
            notes.append(f"{repo}: name edits NOT CHECKED ({err})")


def capture(since, seen, notes):
    """Copy every recent post naming a chip, so a later edit or deletion cannot take the text."""
    stamp = f"{since}T00:00:00Z"
    feeds = (f"issues?state=all&since={stamp}&per_page=100",
             f"issues/comments?since={stamp}&per_page=100",
             f"pulls/comments?since={stamp}&per_page=100")
    for repo in tracker.REPOS:
        for feed in feeds:
            path = f"repos/{repo}/{feed}"
            while path:
                page, path, err = gh(path)
                if err:
                    notes.append(f"{repo} {feed.split('?')[0]}: copies INCOMPLETE ({err})")
                    break
                for item in page:
                    text = f"{item.get('title') or ''}\n{item.get('body') or ''}"
                    key = f"copy|{item['html_url']}|{text}"
                    if tracker.NAMES.search(text) and key not in seen:
                        seen.add(key)
                        yield {"url": item["html_url"], "author": (item.get("user") or {}).get("login"),
                               "created": item["created_at"], "updated": item["updated_at"], "text": text}


def history_rewrites(since, seen, notes):
    every = rewritten.events

    def recent(repo):
        found, repo_notes = every(repo)
        return [e for e in found if e["timestamp"] >= since], repo_notes

    rewritten.events = recent
    for repo in (ROOT / "repos.txt").read_text().split():
        try:
            summary, hits = rewritten.scan(repo)
        except Exception as err:  # one bad repo must not end the run; it is reported
            notes.append(f"{repo}: history NOT CHECKED ({type(err).__name__})")
            continue
        if summary["cut"] or summary["failed"]:
            notes.append(f"{repo}: history, {summary['cut']} over the cap, {summary['failed']} failed")
        for hit in hits:
            key = f"rewrite|{repo}|{hit['before']}|{hit['file']}|{hit['line']}"
            if key not in seen:
                seen.add(key)
                yield hit


def summarize(removals, rewrites, gone, notes):
    by_author = defaultdict(list)
    for h in removals:
        by_author[h["author"]].append(h)
    # URLs and logins go in code spans: no mentions, no back-links on the public threads.
    text = ["## Accounts whose edits removed chip names", ""]
    for author, hs in sorted(by_author.items(), key=lambda kv: -len(kv[1])):
        names = ", ".join(sorted({n for h in hs for n in h["removed"]}))
        text.append(f"- `{author}`: {len({h['url'] for h in hs})} posts; {names}; e.g. `{hs[0]['url']}`")
    text += ["", "## Unusual names found only in rewritten or deleted branches", ""]
    text += [f"- `{h['repo']}` `{h['before'][:10]}` `{h['file']}`: `{h['line'][:120]}`"
             for h in rewrites if h["strong"]][:40]
    text += ["", "## Watched repos newly returning 404", ""] + [f"- `{r}`" for r in gone]
    text += ["", "## Gaps in this report", "",
             "- Review comments, commit messages and deleted posts are not checked.",
             "- An edit that does not mark its thread as updated is missed (2 of 89 known posts).",
             "- A removed name can be an ordinary rewrite. Read before passing on."]
    text += [f"- {n.replace('https://', '')}" for n in notes[:30]]
    if len(notes) > 30:
        text.append(f"- {len(notes) - 30} more gap notes, see the run log")
    return "\n".join(text)[:60000]


def issue(title, body):
    subprocess.run(["gh", "issue", "create", "--title", title, "--body-file", "-"],
                   input=body, text=True, check=True, env=ENV, cwd=ROOT)


def find_new_papers():
    """Search OpenAlex, then read any candidate with a alternate name that has not been read yet."""
    find_papers.main()
    read = arxiv.OUT / "seen.txt"
    done = set(read.read_text().split()) if read.exists() else set()
    with open(arxiv.OUT / "candidates.csv") as f:
        new = [r["id"] for r in csv.DictReader(f)
               if r["id"] not in done and re.search(r"L20|H20[DZ]|B[23]0Z|CF-NG", r["terms"])]
    print(len(new), "new candidate papers to read")
    if new:
        argv, sys.argv = sys.argv, ["arxiv.py", *new[:100]]
        try:
            arxiv.main()
        finally:
            sys.argv = argv


def main():
    if "--papers" in sys.argv:  # only the arXiv steps
        find_new_papers()
        paper_watch.main()
        report.main()
        return
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    days = [str(today - dt.timedelta(days=n)) for n in (1, 0)]
    since = days[0]
    OUT.mkdir(exist_ok=True)
    seen = lines(OUT / "seen.txt")
    seen_hash = lambda key: str(__import__("hashlib").sha1(key.encode()).hexdigest()[:16])
    store = HashedSet(seen, seen_hash)
    notes = []

    deleted = []
    removals = list(name_removals(days, since, store, notes, deleted))
    write(today, "history_deleted", read(today, "history_deleted") + deleted)
    write(today, "removals", read(today, "removals") + removals)
    with open(OUT / "runs.jsonl", "a") as f:  # public_issue.py does not send for a week with a missing or incomplete day
        f.write(json.dumps({"day": str(today), "at": now.isoformat(timespec="minutes"), "gaps": notes}) + "\n")
    print("removals", len(removals), flush=True)

    copies = list(capture(since, store, notes))
    write(today, "saved", read(today, "saved") + copies)
    print("saved", len(copies), flush=True)

    before = lines(OUT / "gone.txt")
    status = {r: gh(f"repos/{r}")[2] for r in (ROOT / "repos.txt").read_text().split()}
    gone = {r for r, err in status.items() if err == "404"}
    newly_gone = sorted(gone - before) if (OUT / "gone.txt").exists() else []
    (OUT / "gone.txt").write_text("\n".join(sorted(gone)) + "\n")

    rewrites = list(history_rewrites(since, store, notes))
    write(today, "rewritten", read(today, "rewritten") + rewrites)
    print("rewritten", len(rewrites), flush=True)
    (OUT / "seen.txt").write_text("\n".join(sorted(store.items)) + "\n")

    if "--no-issue" in sys.argv:
        print(summarize(removals, rewrites, newly_gone, notes))
        return
    posts = defaultdict(set)
    for h in removals:
        posts[h["author"]].add(h["url"])
    counts = {a: len(urls) for a, urls in posts.items()}
    try:
        if today.weekday() == 0 or "--digest" in sys.argv:
            find_new_papers()
        papers = paper_watch.main() if today.weekday() == 0 or "--digest" in sys.argv else []
    except (Exception, SystemExit) as err:  # arXiv being down must not end the run
        papers = [f"- papers NOT CHECKED ({err})"]
    report.main()
    if papers:
        issue(f"arXiv versions {today}", "\n".join(["## Papers that dropped a chip name", ""] + papers))
    big = [a for a, n in counts.items() if n >= ALERT]
    if big or newly_gone:
        issue(f"Alert {today}: {len(big)} mass edits, {len(newly_gone)} repos gone",
              summarize([h for h in removals if h["author"] in big], [], newly_gone, notes))
    if today.weekday() == 0 or "--digest" in sys.argv:
        week = [str(today - dt.timedelta(days=n)) for n in range(7)]
        issue(f"Weekly digest to {today}",
              summarize([h for d in week for h in read(d, "removals")],
                        [h for d in week for h in read(d, "rewritten")], sorted(gone), notes)
              .replace("newly returning 404", "returning 404 (all)"))


class HashedSet:
    """A set of seen keys, stored as short hashes."""

    def __init__(self, items, digest):
        self.items, self.digest = items, digest

    def __contains__(self, key):
        return self.digest(key) in self.items

    def add(self, key):
        self.items.add(self.digest(key))


if __name__ == "__main__":
    main()
