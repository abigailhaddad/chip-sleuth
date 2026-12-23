"""Checks on the newer watchers with made-up data; no network. Run: python3 test_watchers.py"""
import datetime as dt
import gzip
import json
import tempfile
from pathlib import Path

import chipnames
import entity_list
import official
import pages
import post_watch as pw
import tracker

tests = {}
tests["chips.yaml has the 15 names"] = len(chipnames.WATCH) == 15 and chipnames.MAPPING["L20D"] == "B300" and chipnames.REAL == ["GB200", "GB300", "B200", "B300"]

rows = ["<TR><TH>Country</TH></TR>", '<TR><TD class="x">CHINA, PEOPLE\'S REPUBLIC OF</TD><TD>Acme Co., Ltd., a.k.a., the following one alias:<br></br>-Acme. 1 Road, Beijing.</TD><TD>All</TD><TD>Denial</TD><TD>91 FR 1, 1/2/26.</TD></TR>',
        "<TR><TD> </TD><TD>Other Limited, 2 Road</TD><TD>All</TD><TD>Denial</TD><TD>91 FR 1</TD></TR>", "<TR><TD>1 A footnote</TD></TR>"]
got, skipped = entity_list.parse("".join(rows))
tests["entity rows, names, country carried down"] = [(e["name"], e["country"]) for e in got] == [("Acme Co., Ltd.", "China, People's Republic Of"), ("Other Limited", "China, People's Republic Of")] and len(skipped) == 1

for text, want in (("smuggled Nvidia processors", True), ("conspiring to export semiconductors to China", True), ("sold export-controlled computer servers", True), ("stole potato chips and a server's tips", False)):
    tests[f"press release: {text}"] = bool(official.CHIPS.search(text)) == want

with tempfile.TemporaryDirectory() as tmp:
    pages.OUT, page = Path(tmp), {}
    (pages.OUT / "x.yaml").write_text("- {id: p, name: P, url: u}")
    pages.ROOT = Path(tmp)
    (Path(tmp) / "pages.yaml").write_text("- {id: p, name: P, url: u}")
    say = lambda t: setattr(pages, "read", lambda p: (t, None))
    say("price\nA100 1 yuan"); first = list(pages.check([]))
    say("price up\nA100 1 yuan"); same = list(pages.check([]))
    say("price up\nL20X 2 yuan"); new = list(pages.check([]))
    tests["page: first read is quiet"] = first == [] and same == []
    tests["page: model names in and out"] = len(new) == 1 and "no longer names A100" in new[0]["title"] and "now names L20X" in new[0]["title"]

    pw.OUT, pw.gh_file = Path(tmp), lambda r, p, s: "ran on L20X"
    c = {"sha": "a" * 40, "html_url": "h", "commit": {"committer": {"date": "2026-12-20T00:00:00Z"}, "message": "m"}}
    head = "diff --git a/f.md b/f.md\n--- a/f.md\n+++ b/f.md\n@@ -1 +1 @@\n"
    pw.ADDED.clear(); pw.keep_added("o/r", c, head + "+ran on L20X\n")
    tests["file that starts naming a chip is copied"] = len(pw.ADDED) == 1 and len(list((Path(tmp) / "added").iterdir())) == 1
    pw.ADDED.clear(); pw.keep_added("o/r", c, head + "-ran on L20X\n+I ran on L20X\n")
    tests["reworded line is not new"] = pw.ADDED == []

    pw.ROOT, folder = Path(tmp), Path(tmp) / "reports/history_deleted"
    folder.mkdir(parents=True)
    pw.evidence.account = lambda who: who
    with gzip.open(folder / "2026-12-20.jsonl.gz", "wt") as f:
        f.write("".join(json.dumps({"url": f"u{i}", "by": "a" if i < 5 else "b", "last": "2026-12-20T01:00:00Z", "deleted": 1, "versions": 3, "names_chip": i == 0}) + "\n" for i in range(9)))
    state = {}
    one, two = list(pw.deleted_history(state, [])), list(pw.deleted_history(state, []))
    tests["5 posts reported once, 4 not"] = len(one) == 1 and "a deleted old versions of 5 posts" in one[0]["title"] and two == []

node = {"url": "u", "author": {"login": "p"}, "body": "x", "userContentEdits": {"nodes": [
    {"editedAt": f"2026-12-2{i}T00:00:00Z", "deletedAt": d, "deletedBy": {"login": "p"} if d else None, "editor": {"login": "p"}, "diff": "x"} for i, d in ((0, "2026-12-21T00:00:00Z"), (1, None))]}}
tracker.graphql = lambda q, f: {"nodes": [node]}
hidden = []
list(tracker.removals(["i"], "2026-12-20", hidden))
tests["any post with deleted versions is recorded"] = len(hidden) == 1 and (hidden[0]["deleted"], hidden[0]["versions"], hidden[0]["names_chip"]) == (1, 2, False)

import re
import timeline
with tempfile.TemporaryDirectory() as tmp:
    timeline.EDITS = Path(tmp) / "edits.csv"
    row = lambda day, who: {"url": "https://github.com/o/r/pull/1", "author": who, "editor": who, "edited": f"{day}T00:00:00Z", "removed": [], "before": "We ran all the tests on 8x B30Z here.", "after": "We ran all the tests on 8x GPU here."}
    timeline.found.load = lambda: [row("2026-12-05", "a")]
    timeline.update_edits()
    timeline.found.load = lambda: [row("2026-12-07", "a"), dict(row("2026-12-07", "github-actions"), url="https://github.com/o/r/pull/2")]
    timeline.update_edits()
    tests["timeline: a post counts once, on its first day, bots out"] = [(r["day"], r["listed_day"]) for r in timeline.read(timeline.EDITS, ("url",)).values()] == [("2026-12-05", "2026-12-05")]
here = Path(__file__).resolve().parent
tests["README links exist"] = not [x for x in re.findall(r"\]\((?!http)([^)#]+)\)", (here / "README.md").read_text()) if not (here / x).exists()]

import evidence
import post_watch as pw
B30 = {"kind": "removed", "name": ["B30Z"], "before": "We ran it on 8x B30Z here.", "after": "We ran it on 8x GPU here."}
look = [{"title": "Big one", "url": "https://github.com/o/r/pull/1", "facts": ["Edited today"], "changes": [B30]}]
dull = [{"title": "Small one", "url": "https://github.com/o/r/pull/2", "facts": [], "quotes": [("Lines", "| B30Z | old row |")], "routine": True}]
gaps = ["Some page: not read (timeout)", "3 of 9 Wayback copies are not confirmed yet"]
page = evidence.markdown(pw.summary(look, dull, gaps), look, dull, *pw.split_gaps(gaps), "Checked 1.", [])
tests["daily email: groups in order, change crossed out"] = (page.index("## Worth a look") < page.index("Big one") < page.index("<del>B30Z</del>") < page.index("## Probably routine") < page.index("Small one")
                                                             < page.index("## Could not check") < page.index("Some page") < page.index("Checked 1.") < page.index("3 of 9 Wayback"))
tests["daily email: summary counts and subject"] = page.startswith("1 worth a look, 1 probably routine, 1 not checked.") and pw.subject_line(look, dull, gaps, {}) == "Chip watch: Big one"
tests["daily email: a failed check is in the subject when nothing is worth a look"] = pw.subject_line([], dull, ["NOT CHECKED: x"], {}) == "Chip watch: a check failed"
tests["daily email: broken lines are joined, list items are not"] = evidence.quoted("Q", "one\r two\r\nthree\n- four")[1].count("<br>") == 2
tests["unexplained and marked names are always worth a look"] = pw.always_look(["L20X", "CF-NG-BZZ2-O"]) and pw.always_look(["L20N"]) and not pw.always_look(["L20X"])
tests["daily email: quiet day"] = pw.summary([], [], []) == "Nothing found today." and pw.subject_line([], [], [], {}) == "Chip watch: still running, nothing found"

bad = [k for k, ok in tests.items() if not ok]
print(f"{len(tests) - len(bad)} of {len(tests)} pass", *bad, sep="\n  FAILED: " if bad else "")
raise SystemExit(bool(bad))
