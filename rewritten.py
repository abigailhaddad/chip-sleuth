"""Find hardware mentions that only exist in force-pushed or deleted history.

Usage: python3 rewritten.py repos.txt
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from common import DATA, STRONG, WEAK, added_lines, gh, quote

PAGES = 3          # pages of 100 activity events per type per repo
PER_REPO = 60      # most recent distinct old heads compared per repo


def events(repo):
    found, notes = [], []
    for kind in ("force_push", "branch_deletion"):
        path = f"repos/{repo}/activity?activity_type={kind}&per_page=100"
        for _ in range(PAGES):
            data, path, err = gh(path)
            if err:
                notes.append(f"{kind}: HTTP {err}")
                break
            found += data
            if not path:
                break
        else:
            notes.append(f"{kind}: more than {PAGES * 100} events, older ones not listed")
    return found, notes


def scan(repo):
    ev, notes = events(repo)
    ev.sort(key=lambda e: e["timestamp"], reverse=True)
    meta, _, err = gh(f"repos/{repo}")
    default = meta["default_branch"] if meta else None
    seen, todo = set(), []
    for e in ev:
        if e["before"] not in seen and set(e["before"]) != {"0"}:
            seen.add(e["before"])
            todo.append(e)
    summary = {"repo": repo, "events": len(ev), "old_heads": len(todo),
               "compared": 0, "failed": 0, "cut": max(0, len(todo) - PER_REPO), "notes": notes}
    hits, head_files = [], {}
    for e in todo[:PER_REPO]:
        base = e["after"] if set(e["after"]) != {"0"} else default
        if not base:
            summary["failed"] += 1
            continue
        cmp_, _, err = gh(f"repos/{repo}/compare/{base}...{e['before']}")
        if err:
            summary["failed"] += 1
            continue
        summary["compared"] += 1
        found = []
        for c in cmp_.get("commits", []):
            msg = c["commit"]["message"]
            found += [("(commit message)", l, c["sha"]) for l in msg.splitlines()
                      if STRONG.search(l) or WEAK.search(l)]
        for f in cmp_.get("files", []):
            if STRONG.search(f["filename"]):
                found.append((f["filename"], "(file name)", e["before"]))
            found += [(f["filename"], l, e["before"]) for l in added_lines(f.get("patch"))
                      if STRONG.search(l) or WEAK.search(l)]
        for name, line, sha in found:
            # Drop lines that survive in the same file on the default branch.
            if name != "(commit message)" and line != "(file name)" and default:
                if name not in head_files:
                    head_files[name] = file_text(repo, name, default)
                if line.strip() in head_files[name]:
                    continue
            hits.append({"repo": repo, "kind": e["activity_type"], "when": e["timestamp"],
                         "ref": e["ref"], "before": e["before"], "commit": sha, "file": name,
                         "line": line.strip()[:200], "strong": bool(STRONG.search(line) or STRONG.search(name))})
    return summary, hits


def file_text(repo, name, ref):
    import base64
    data, _, err = gh(f"repos/{repo}/contents/{quote(name)}?ref={quote(ref)}")
    if err or not isinstance(data, dict) or data.get("encoding") != "base64":
        return ""
    return base64.b64decode(data["content"]).decode("utf-8", "replace")


def main():
    repos = [r.strip() for r in open(sys.argv[1]) if r.strip()]
    seen_lines = set()
    with ThreadPoolExecutor(4) as ex, open(DATA / "summary.jsonl", "w") as s, open(DATA / "hits.jsonl", "w") as h:
        for summary, hits in ex.map(scan, repos):
            s.write(json.dumps(summary) + "\n")
            for x in hits:
                key = (x["repo"], x["file"], x["line"])
                if key not in seen_lines:
                    seen_lines.add(key)
                    h.write(json.dumps(x) + "\n")
            s.flush(); h.flush()
            print(summary["repo"], summary["events"], summary["compared"], len(hits), flush=True)


if __name__ == "__main__":
    main()
