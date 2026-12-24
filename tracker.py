"""Watch for GPU names edited out of GitHub posts, and watched repos that disappear.

Usage: python3 tracker.py [SINCE_DATE]     (default: two days ago, UTC)

Writes data/reports/<today>.md and keeps the old text of every hit in data/reports/<today>.jsonl,
because edit history can be deleted later. Meant to run daily; output holds logins, so it
stays in data/.
"""
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import chipnames
from common import DATA, ENV, gh

NAMES = chipnames.regex(chipnames.WATCH, r"CF-NG-[A-Z0-9-]+|\b(?:L20[A-Z]|B30A)\b|GB300|GB200|B300|B200")
REPOS = """sgl-project/sglang vllm-project/vllm NVIDIA/TensorRT-LLM flashinfer-ai/flashinfer
tile-ai/tilelang verl-project/verl THUDM/slime deepseek-ai/DeepGEMM deepseek-ai/DeepEP
inclusionAI/cuLA areal-project/AReaL MoonshotAI/FlashKDA QwenLM/FlashQLA kvcache-ai/Mooncake
kvcache-ai/ktransformers PaddlePaddle/Paddle PaddlePaddle/FastDeploy bytedance-iaas/AsymGEMM
ByteDance-Seed/VeOmni Tencent/hpc-ops MiniMax-AI/MSA NVIDIA/cudnn-frontend NVIDIA/nccl
Tencent-Hunyuan/FlashTopK yulangz/WeftMoE eigent-ai/agenticrl-bench
vllm-project/vllm-omni vllm-project/vllm-gr vllm-project/afd-plugin modelscope/FunASR InferMatrixLab/InferRSI
InferMatrixLab/system1-omni X-GenGroup/Flow-Factory QwenAudio/Qwen-Audio-Jev fla-org/flash-linear-attention
openJiuwen-ai/agent-infer redai-studio/Relax NVIDIA/Megatron-LM Interactive-Active-AI/NextTransformer""".split()  # the last 13 were added 2026-12-23 and are covered from 2026-12-21
EDITS = "lastEditedAt url author{login}"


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


def current(repo, notes):
    """The repo's name now, or None if it cannot be read. Search does not follow renames: it returns 0 results without an error."""
    info, _, err = gh(f"repos/{repo}")
    if err:
        notes.append(f"{repo}: name edits NOT CHECKED ({err})")
        return None
    if info["full_name"].lower() != repo.lower():
        notes.append(f"{repo} is now {info['full_name']}: checked under the new name; update REPOS in tracker.py")
    return info["full_name"]


def edited_posts(repo, day, notes):
    """(id, url) of bodies and comments edited on or after `day`, in threads updated that day."""
    query = f"""query($q:String!){{search(query:$q,type:ISSUE,first:50 AFTER){{
      issueCount pageInfo{{hasNextPage endCursor}} nodes{{
      ... on Issue{{id {EDITS} comments(last:100){{totalCount nodes{{id {EDITS}}}}}}}
      ... on PullRequest{{id {EDITS} comments(last:100){{totalCount nodes{{id {EDITS}}}}}}}}}}}}}"""
    start = dt.datetime.fromisoformat(day + "T00:00:00+00:00")
    windows = [(start, start + dt.timedelta(days=1, seconds=-1))]
    while windows:
        lo, hi = windows.pop()
        after = None
        while True:
            q = query.replace("AFTER", f',after:"{after}"' if after else "")
            span = f"{lo:%Y-%m-%dT%H:%M:%SZ}..{hi:%Y-%m-%dT%H:%M:%SZ}"
            page = graphql(q, [("q", f"repo:{repo} updated:{span}")])["search"]
            # GitHub returns at most 1000 results, so halve any window that has more.
            if page["issueCount"] > 1000 and not after:
                if hi - lo < dt.timedelta(minutes=2):
                    notes.append(f"{repo} {span}: {page['issueCount']} threads, only 1000 searchable")
                else:
                    mid = lo + (hi - lo) / 2
                    mid = mid.replace(microsecond=0)
                    windows += [(lo, mid), (mid + dt.timedelta(seconds=1), hi)]
                    break
            yield from posts_in(page["nodes"], day, notes)
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]


def posts_in(threads, day, notes):
    for t in threads:
        if t["comments"]["totalCount"] > 100:
            notes.append(f"{t['url']}: only the last 100 comments checked")
        for post in [t] + t["comments"]["nodes"]:
            if (post["lastEditedAt"] or "") >= day:
                yield post["id"]


def history_deleted(node, edits, since):
    """A row if someone deleted old versions of this post from its edit history since `since`, and a surviving version has a name the post no longer has.

    The surviving version is usually one a bot saved. If no version with the name survives, there is nothing to compare and this finds nothing.
    """
    cut = [e for e in edits if e["deletedAt"]]
    if not cut or max(e["deletedAt"] for e in cut) < since:
        return None
    now = set(NAMES.findall(node["body"] or ""))
    kept = [(set(NAMES.findall(e["diff"] or "")) - now, e) for e in edits if not e["deletedAt"]]
    gone = set().union(*(g for g, _ in kept)) if kept else set()
    if not gone:
        return None
    last = max(cut, key=lambda e: e["deletedAt"])
    # Show the surviving version with the most alternate names, then the most names, then the newest.
    shows = max((x for x in kept if x[0]), key=lambda x: (len(x[0] & set(chipnames.WATCH)), len(x[0]), x[1]["editedAt"]))[1]
    return {"url": node["url"], "author": (node["author"] or {}).get("login"), "editor": (last["deletedBy"] or {}).get("login"),
            "edited": last["deletedAt"], "removed": sorted(gone), "before": shows["diff"], "after": node["body"],
            "history": {"deleted": len(cut), "versions": len(edits), "shown_in": shows["editedAt"]}}


def removals(ids, since, deleted=None):
    """One row per edit that took a chip name out. If `deleted` is a list, every post with versions deleted from its history since then is added to it."""
    query = """query($ids:[ID!]!){nodes(ids:$ids){... on Comment{body author{login}
      userContentEdits(first:100){nodes{editedAt deletedAt deletedBy{login} editor{login} diff}}}
      ... on Issue{url} ... on PullRequest{url} ... on IssueComment{url}}}"""
    for i in range(0, len(ids), 20):
        fields = [("ids[]", x) for x in ids[i:i + 20]]
        for node in graphql(query, fields)["nodes"]:
            edits = sorted((node.get("userContentEdits") or {}).get("nodes", []), key=lambda e: e["editedAt"])
            if not edits:
                continue
            cut = [e for e in edits if e["deletedAt"]]
            if deleted is not None and cut and max(e["deletedAt"] for e in cut) >= since:
                last = max(cut, key=lambda e: e["deletedAt"])
                deleted.append({"url": node["url"], "author": (node["author"] or {}).get("login"), "by": (last["deletedBy"] or {}).get("login") or "unknown", "last": last["deletedAt"],
                                "deleted": len(cut), "versions": len(edits), "names_chip": any(NAMES.search(e["diff"] or "") for e in edits if not e["deletedAt"])})
            hidden = history_deleted(node, edits, since)
            if hidden:
                yield hidden
            # Each entry's "diff" is the full text as of that edit. For a version deleted from the history it is just the word "deleted".
            edits = [e for e in edits if not e["deletedAt"]]
            if not edits:
                continue
            now = set(NAMES.findall(node["body"] or ""))
            # One row per edit, so a later edit (often a bot's) does not hide who took the name out or the sentence as it was.
            for old, new in zip(edits, edits[1:]):
                gone = set(NAMES.findall(old["diff"] or "")) - set(NAMES.findall(new["diff"] or "")) - now
                if gone and new["editedAt"] >= since:
                    yield {"url": node["url"], "author": (node["author"] or {}).get("login"),
                           "editor": (new["editor"] or {}).get("login"), "edited": new["editedAt"],
                           "removed": sorted(gone), "before": old["diff"], "after": new["diff"]}


def main():
    today = dt.datetime.now(dt.timezone.utc).date()
    since = sys.argv[1] if len(sys.argv) > 1 else str(today - dt.timedelta(days=2))
    days = [str(dt.date.fromisoformat(since) + dt.timedelta(days=n))
            for n in range((today - dt.date.fromisoformat(since)).days + 1)]
    notes, hits, checked = [], [], 0
    for repo in filter(None, (current(r, notes) for r in REPOS)):
        try:
            ids = sorted({i for day in days for i in edited_posts(repo, day, notes)})
            found = list(removals(ids, since))
        except RuntimeError as err:
            notes.append(f"{repo}: NOT CHECKED ({err})")
            continue
        checked += len(ids)
        hits += found
        print(repo, len(ids), "edited posts,", len(found), "lost a name", flush=True)
    watched = [r.strip() for r in (Path(__file__).resolve().parent / "repos.txt").read_text().split()]
    gone = [r for r in watched if gh(f"repos/{r}")[2] == "404"]

    out = DATA / "reports"
    out.mkdir(exist_ok=True)
    (out / f"{today}.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hits))
    by_author = {}
    for h in hits:
        by_author.setdefault(h["author"], []).append(h)
    lines = [f"# GPU name watch, {today}", "",
             f"Edits since {since} (UTC) in {len(REPOS)} repos. {checked} edited posts checked, "
             f"{len(hits)} lost a name.", "", "## Names removed, by post author", ""]
    for author, hs in sorted(by_author.items(), key=lambda kv: -len(kv[1])):
        names = sorted({n for h in hs for n in h["removed"]})
        lines.append(f"- **{author}**: {len(hs)} posts; {', '.join(names)}; e.g. {hs[0]['url']}")
    lines += ["", f"## Watched repos returning 404 ({len(gone)} of {len(watched)})", ""]
    lines += [f"- {r}" for r in gone]
    lines += ["", "## Not covered", "",
              "- Pull request review comments, commit messages, deleted posts, force pushes.",
              "- A name still present anywhere in a post does not count as removed.",
              "- A 404 does not say why. Bots and ordinary rewrites also remove names: read before reporting."]
    lines += [f"- {n}" for n in notes]
    (out / f"{today}.md").write_text("\n".join(lines) + "\n")
    print("report", out / f"{today}.md")


if __name__ == "__main__":
    main()
