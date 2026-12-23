"""OpenAlex authorship institutions for each candidate paper: a second source for 'which org'.

Writes data/research/labs/openalex.json: id -> {institutions: {name: n_authors}, countries, status}.
OpenAlex assigns institutions from the printed affiliations; it can be wrong or empty, so the table
also shows the e-mail domains read from the paper itself and any disagreement is reviewed by hand.
"""
import json
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

import find_papers

ROOT = Path(__file__).resolve().parent
CAND = ROOT / "data/research/hunt/ax_candidates.json"
OUT = ROOT / "data/research/labs/openalex.json"


def main():
    res = json.load(open(OUT)) if OUT.exists() else {}
    for n, pid in enumerate(sorted(json.load(open(CAND)), reverse=True)):
        if pid in res and res[pid].get("status") == "ok":
            continue
        p = {"filter": f"doi:https://doi.org/10.48550/arxiv.{pid}", "api_key": find_papers.key(),
             "select": "id,title,publication_date,authorships"}
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    "https://api.openalex.org/works?" + urllib.parse.urlencode(p),
                    headers={"User-Agent": "research-script"}), timeout=60) as r:
                b = json.load(r)
        except Exception as e:
            res[pid] = {"status": f"error {type(e).__name__}"}
            continue
        if not b["results"]:
            res[pid] = {"status": "not found"}
        else:
            inst, ctry = Counter(), Counter()
            w = b["results"][0]
            for a in w["authorships"]:
                for i in a.get("institutions") or []:
                    inst[i["display_name"]] += 1
                    ctry[i.get("country_code") or "?"] += 1
            res[pid] = {"status": "ok", "n_authors": len(w["authorships"]),
                        "institutions": dict(inst), "countries": dict(ctry)}
        if n % 20 == 0:
            OUT.write_text(json.dumps(res, indent=1))
            print(n, flush=True)
        time.sleep(0.3)
    OUT.write_text(json.dumps(res, indent=1))
    c = Counter(v["status"] for v in res.values())
    print("DONE", dict(c))


if __name__ == "__main__":
    main()
