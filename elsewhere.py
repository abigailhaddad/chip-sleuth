"""Where do lab-repo contributors commit outside the lab's own org?

Output holds personal logins: it stays in data/ (ignored by git).
Public events only reach back about 90 days, at most 300 per person.

Usage: python3 elsewhere.py
"""
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from common import DATA, gh

LAB_REPOS = """deepseek-ai/DeepGEMM deepseek-ai/DeepEP deepseek-ai/FlashMLA deepseek-ai/3FS
MoonshotAI/FlashKDA MoonshotAI/MoonEP MoonshotAI/checkpoint-engine
QwenLM/FlashQLA inclusionAI/cuLA inclusionAI/AReaL
Tencent/hpc-ops Tencent-Hunyuan/FlashTopK bytedance-iaas/AsymGEMM ByteDance-Seed/VeOmni
MiniMax-AI/MSA""".split()
TOP = 15  # contributors per lab repo


def main():
    people = defaultdict(set)
    for repo in LAB_REPOS:
        data, _, err = gh(f"repos/{repo}/contributors?per_page={TOP}")
        if err:
            print("skipped", repo, err)
            continue
        for c in data:
            if c["type"] == "User":
                people[c["login"]].add(repo.split("/")[0])
    labs = {r.split("/")[0].lower() for r in LAB_REPOS}

    def activity(login):
        out, path = [], f"users/{login}/events/public?per_page=100"
        while path:
            data, path, err = gh(path)
            if err:
                break
            out += data
        return login, out

    outside = defaultdict(lambda: {"people": set(), "labs": set(), "types": defaultdict(int)})
    with ThreadPoolExecutor(4) as ex:
        for login, ev in ex.map(activity, people):
            for e in ev:
                if e["type"] not in ("PushEvent", "PullRequestEvent", "CreateEvent", "IssuesEvent"):
                    continue
                name = e["repo"]["name"]
                if name.split("/")[0].lower() in labs:
                    continue
                o = outside[name]
                o["people"].add(login)
                o["labs"] |= people[login]
                o["types"][e["type"]] += 1
    rows = [{"repo": k, "people": sorted(v["people"]), "labs": sorted(v["labs"]), "types": v["types"]}
            for k, v in outside.items()]
    rows.sort(key=lambda r: (-len(r["people"]), -sum(r["types"].values())))
    (DATA / "elsewhere.json").write_text(json.dumps({"people": len(people), "repos": rows}, indent=1))
    print("people", len(people), "outside repos", len(rows))


if __name__ == "__main__":
    main()
