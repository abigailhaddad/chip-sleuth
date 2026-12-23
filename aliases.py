"""Search public GitHub for alternate GPU names, and set aside repos already reported.

Aliases come from the Promontory Labs glossary (promontorylabs.com/blog/chips-1/).
Code search only covers default branches and returns at most 100 results a page.

Usage: python3 aliases.py [known_repos_file ...]
"""
import json
import sys
import time
from urllib.parse import quote

from common import DATA, gh

from chipnames import WATCH as ALIASES  # the one list; see chipnames.py
PAGES = 3


def search(kind, query):
    out, total = [], 0
    path = f"search/{kind}?q={quote(query)}&per_page=100"
    for _ in range(PAGES):
        data, path, err = gh(path)
        time.sleep(7)  # code search allows about 10 requests a minute
        if err:
            return out, total, err
        total = data["total_count"]
        out += data["items"]
        if not path:
            break
    return out, total, None


def main():
    known = set()
    for f in sys.argv[1:]:
        known |= {l.split(",")[0].strip().lower() for l in open(f) if "/" in l}
    repos, log = {}, []
    for a in ALIASES:
        for kind, query in (("code", f'"NVIDIA {a}"'), ("issues", f'"NVIDIA {a}"'), ("commits", f'"NVIDIA {a}"')):
            items, total, err = search(kind, query)
            log.append({"kind": kind, "alias": a, "total": total, "fetched": len(items), "error": err})
            print(kind, a, total, len(items), err or "", flush=True)
            for i in items:
                name = (i["repository"]["full_name"] if "repository" in i
                        else i["repository_url"].split("/repos/")[1])
                r = repos.setdefault(name, {"aliases": set(), "where": []})
                r["aliases"].add(a)
                r["where"].append([kind, a, i.get("path") or i.get("title") or i["commit"]["message"].split("\n")[0][:100],
                                   i["html_url"]])
    rows = [{"repo": k, "known": k.lower() in known, "aliases": sorted(v["aliases"]), "where": v["where"]}
            for k, v in repos.items()]
    (DATA / "aliases.json").write_text(json.dumps({"searches": log, "repos": rows}, indent=1))
    print("repos", len(rows), "not already known", sum(not r["known"] for r in rows))


if __name__ == "__main__":
    main()
