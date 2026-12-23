"""Checks on public_issue.py and tracker.removals with made-up posts; no network. Run: python3 test_public_issue.py"""
import datetime as dt
import html
import re

import public_issue as pi
import public_preview
import tracker


def edit(at, who, text):
    return {"editedAt": at, "deletedAt": None, "deletedBy": None, "editor": {"login": who}, "diff": text}


def post(n, who, before, after, at="2026-12-17T04:00:00Z"):
    return {"url": f"https://github.com/o/r/pull/{n}", "author": who, "editor": who, "edited": at, "removed": [], "before": before, "after": after}


def body(rows, now=lambda url: ("", None)):
    public_preview.load, public_preview.commits, pi.body_now = (lambda: rows), (lambda lo, hi: []), now
    return pi.build(dt.date(2026, 12, 14), dt.date(2026, 12, 20))


tests = {}
# A bot's later edit must not hide the person's edit (sglang PR 55269 and others, 2026-12).
B = "We ran all the tests on 8x B30Z with driver 580."
A = "We ran all the tests on 8x GPU with driver 580."
node = {"url": "u", "author": {"login": "p"}, "body": A + " Done.", "userContentEdits": {"nodes": [
    edit("2026-12-01T00:00:00Z", "p", B), edit("2026-12-17T01:00:00Z", "p", A), edit("2026-12-17T02:00:00Z", "github-actions", A + " Done.")]}}
tracker.graphql = lambda q, f: {"nodes": [node]}
got = list(tracker.removals(["x"], "2026-12-16"))
tests["a person's edit is kept when a bot edits later"] = [(r["editor"], r["before"], r["after"]) for r in got] == [("p", B, A)]
tests["an edit before the window is not reported"] = not list(tracker.removals(["x"], "2026-12-18"))

subject, text, _ = body([post(1, "secretname", B, A + " Thanks @secretname")])
shown = html.unescape(re.sub(r"<[^>]+>", "", text))
tests["subject"] = subject == "Chip watch: week of December 14–20, 2026"
tests["account name only in links"] = "secretname" not in shown
tests["name and before/after shown"] = "B30Z for the B300" in shown and "8x B30Z" in shown and "8x GPU" in shown
tests["nothing found, no issue"] = body([])[0] is None
tests["name put back, left out"] = body([post(1, "a", B, A)], lambda u: (B, None))[0] is None
tests["deleted post says so"] = pi.T["offline"] in body([post(1, "a", B, A)], lambda u: ("", "404"))[1]
try:
    body([post(1, "a", B, A)], lambda u: ("", "500"))
    tests["unreadable post stops the issue"] = False
except RuntimeError:
    tests["unreadable post stops the issue"] = True
text = body([post(n, "a", B, A) for n in range(1, 8)])[1]
tests["a cut list says so"] = "3 of the 7 posts:" in text and text.count("Before:") == 3
real = [post(n, "a", B.replace("B30Z", "B300"), A) for n in range(1, 8)]
tests["real names: a burst counts, one does not"] = body(real)[0] is not None and body(real[:1])[0] is None

lo, hi = dt.date(2026, 12, 14), dt.date(2026, 12, 20)
runs = [{"day": f"2026-12-{d}", "gaps": []} for d in range(15, 22)]
tests["complete week passes"] = pi.unchecked(lo, hi, {"day": "2026-12-21"}, runs) == []
tests["missing day holds"] = len(pi.unchecked(lo, hi, {"day": "2026-12-21"}, runs[1:])) == 1
tests["unchecked repo holds"] = len(pi.unchecked(lo, hi, {"day": "2026-12-21"}, runs[1:] + [{"day": "2026-12-15", "gaps": ["x: name edits NOT CHECKED (404)"]}])) == 1
tests["stale file check holds"] = len(pi.unchecked(lo, hi, {"day": "2026-12-20"}, runs)) == 1

bad = [k for k, ok in tests.items() if not ok]
print(f"{len(tests) - len(bad)} of {len(tests)} pass", *bad, sep="\n  FAILED: " if bad else "")
raise SystemExit(bool(bad))
