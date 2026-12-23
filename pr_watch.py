"""Record the state of NVIDIA/cudnn-frontend PR 3423 (open as of 2026-12-18) to data/leads/pr3423/log.jsonl.
Run by hand or from cron: python3 pr_watch.py. Prints a line when state, merge, head commit or comment count changes."""
import json, subprocess, datetime, pathlib
D = pathlib.Path(__file__).parent / "data/leads/pr3423"; D.mkdir(parents=True, exist_ok=True)
def api(p): return json.loads(subprocess.run(["gh", "api", p], capture_output=True, text=True, check=True).stdout)
pr = api("repos/NVIDIA/cudnn-frontend/pulls/3423"); cm = api("repos/NVIDIA/cudnn-frontend/issues/3423/comments?per_page=100")
rec = {"checked": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes"), "state": pr["state"], "merged_at": pr["merged_at"],
       "head": pr["head"]["sha"][:8], "commits": pr["commits"], "comments": len(cm), "humans_nvidia": [c["user"]["login"] for c in cm if c["user"]["type"] != "Bot" and c["author_association"] in ("MEMBER", "COLLABORATOR", "OWNER")]}
log = D / "log.jsonl"; last = json.loads(log.read_text().splitlines()[-1]) if log.exists() else {}
log.open("a").write(json.dumps(rec) + "\n")
key = lambda r: {k: r.get(k) for k in ("state", "merged_at", "head", "comments", "humans_nvidia")}
print("CHANGED" if key(rec) != key(last) else "same", rec)
