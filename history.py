"""When were GPU names edited out? Every removal since a start date, not just today's.

Usage: python3 history.py [START_DATE]     (default 2026-10-01)

Writes data/history/events.jsonl, one row per edit that removed a name from a post
(and the name has not come back). Each thread is looked up once, so this is one pass.
"""
import datetime as dt
import json
import subprocess
import sys
import time

import tracker
from common import DATA, ENV

REPOS = """sgl-project/sglang vllm-project/vllm NVIDIA/TensorRT-LLM flashinfer-ai/flashinfer
NVIDIA/cudnn-frontend inclusionAI/cuLA deepseek-ai/DeepEP""".split()


def graphql(query, fields):
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for k, v in fields:
        args += ["-F", f"{k}={v}"]
    for attempt in range(12):
        p = subprocess.run(args, capture_output=True, text=True, env=ENV)
        if not p.returncode:
            return json.loads(p.stdout)["data"]
        limited = "rate limit" in (p.stderr + p.stdout).lower()
        time.sleep(600 if limited else 20 * (attempt + 1))
    raise RuntimeError(p.stderr[:200] or p.stdout[:200])


tracker.graphql = graphql


def events(ids, since):
    query = """query($ids:[ID!]!){nodes(ids:$ids){... on Comment{body author{login}
      userContentEdits(first:50){totalCount nodes{editedAt deletedAt editor{login} diff}}}
      ... on Issue{url} ... on PullRequest{url} ... on IssueComment{url}}}"""
    for i in range(0, len(ids), 20):
        for node in graphql(query, [("ids[]", x) for x in ids[i:i + 20]])["nodes"]:
            history = node.get("userContentEdits") or {"nodes": []}
            edits = sorted((e for e in history["nodes"] if not e["deletedAt"]), key=lambda e: e["editedAt"])
            now = set(tracker.NAMES.findall(node.get("body") or ""))
            for old, new in zip(edits, edits[1:]):
                gone = (set(tracker.NAMES.findall(old["diff"] or ""))
                        - set(tracker.NAMES.findall(new["diff"] or "")) - now)
                if gone and new["editedAt"] >= since:
                    yield {"url": node["url"], "author": (node["author"] or {}).get("login"),
                           "editor": (new["editor"] or {}).get("login"), "edited": new["editedAt"],
                           "removed": sorted(gone), "before": old["diff"], "after": new["diff"],
                           "history_cut": history["totalCount"] > len(history["nodes"])}


def main():
    since = sys.argv[1] if len(sys.argv) > 1 else "2026-10-01"
    out = DATA / "history"
    out.mkdir(exist_ok=True)
    start = dt.date.fromisoformat(since)
    weeks = []
    today = dt.datetime.now(dt.timezone.utc).date()
    while start <= today:
        weeks.append((str(start), str(min(start + dt.timedelta(days=6), today))))
        start += dt.timedelta(days=7)
    seen = set()
    with open(out / "events.jsonl", "w") as f:
        for repo in REPOS:
            for lo, hi in reversed(weeks):
                notes = []
                ids = sorted(set(threads_between(repo, lo, hi, since, notes)) - seen)
                seen.update(ids)
                found = 0
                for e in events(ids, since):
                    f.write(json.dumps(dict(e, repo=repo)) + "\n")
                    found += 1
                f.flush()
                print(repo, lo, hi, len(ids), "edited posts,", found, "removals", *notes[:3], flush=True)


def threads_between(repo, lo, hi, since, notes):
    """Posts edited since the start date, in threads last updated between lo and hi."""
    query = f"""query($q:String!){{search(query:$q,type:ISSUE,first:50 AFTER){{
      issueCount pageInfo{{hasNextPage endCursor}} nodes{{
      ... on Issue{{id {tracker.EDITS} comments(last:100){{totalCount nodes{{id {tracker.EDITS}}}}}}}
      ... on PullRequest{{id {tracker.EDITS} comments(last:100){{totalCount nodes{{id {tracker.EDITS}}}}}}}}}}}}}"""
    windows = [(dt.datetime.fromisoformat(lo + "T00:00:00+00:00"),
                dt.datetime.fromisoformat(hi + "T23:59:59+00:00"))]
    while windows:
        a, b = windows.pop()
        after = None
        while True:
            q = query.replace("AFTER", f',after:"{after}"' if after else "")
            span = f"{a:%Y-%m-%dT%H:%M:%SZ}..{b:%Y-%m-%dT%H:%M:%SZ}"
            page = graphql(q, [("q", f"repo:{repo} updated:{span}")])["search"]
            if page["issueCount"] > 1000 and not after and b - a > dt.timedelta(minutes=2):
                mid = (a + (b - a) / 2).replace(microsecond=0)
                windows += [(a, mid), (mid + dt.timedelta(seconds=1), b)]
                break
            yield from tracker.posts_in(page["nodes"], since, notes)
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]


if __name__ == "__main__":
    main()
