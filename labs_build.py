"""Build the org-level table from labs/raw (paper text) + labs/openalex.json (affiliations).

Writes data/research/labs/table.csv (one row per paper) and orgs.md (one block per org).
'testbed' = a sentence that says the authors ran something on a named Blackwell chip (count x chip,
'on ... B200', 'experiments ... B200', 'node/cluster/server ... B200'). 'mention' = the chip is named
but the sentence reads as a spec, comparison or citation. The tag is a regex first pass; every
testbed row is read by hand before it is used, and a sample of mention rows is read for misses.
"""
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "data/research/labs"
CHIP = r"(?:GB300|GB200|B300|B200)"
COUNT = r"(?:\d+|one|two|three|four|eight|sixteen|a single|single)"
USE = [
    re.compile(rf"{COUNT}\s*(?:[×x]|\s)\s*(?:NVIDIA\s+)?(?:HGX\s+|DGX\s+)?{CHIP}", re.I),
    re.compile(rf"\b(?:on|using|with|across|over)\s+(?:an?\s+|the\s+|our\s+)?(?:{COUNT}\s+)?(?:NVIDIA\s+)?(?:HGX\s+|DGX\s+)?{CHIP}"),
    re.compile(rf"(?:experiments?|evaluations?|benchmarks?|testbed|trained|measured|implemented|ran|run)\b.{{0,120}}{CHIP}", re.I),
    re.compile(rf"{CHIP}.{{0,80}}(?:node|cluster|server|machine|testbed|GPUs?\s+(?:are|were))", re.I),
]
NOT_USE = re.compile(r"Report Issue|Back to Abstract|\(\s*NVIDIA,\s*20\d\d\s*\)|\bwhitepaper\b|\bdatasheet\b|Table of Contents", re.I)
COMPANY = re.compile(r"Alibaba|Ant Group|Tencent|ByteDance|Huawei|Baidu|Jingdong|JD\b|Kuaishou|Xiaohongshu|Meituan|"
                     r"Moonshot|MiniMax|Zhipu|DeepSeek|StepFun|Xiaomi|Honor|OPPO|vivo|iFlytek|SenseTime|Shanghai AI|"
                     r"Shanghai Innovation|Infinigence|Zhejiang Lab|Peng Cheng|BAAI|Beijing Academy|Microsoft Research Asia|"
                     r"Lenovo|Inspur|China Mobile|China Telecom|Unicom", re.I)


def tag(sentences):
    use = [s for s in sentences if not NOT_USE.search(s) and any(p.search(s) for p in USE)]
    return use


def main():
    oa = json.load(open(LAB / "openalex.json"))
    rows = []
    for f in sorted((LAB / "raw").glob("*.json")):
        d = json.load(open(f))
        if d.get("no_text"):
            rows.append({"id": d["id"], "class": "no text"})
            continue
        use = tag(d["sentences"])
        inst = oa.get(d["id"], {}).get("institutions", {})
        rows.append({
            "id": d["id"],
            "class": "testbed" if use else ("mention" if d["sentences"] else "none found in text"),
            "companies": "; ".join(sorted(i for i in inst if COMPANY.search(i))),
            "institutions": "; ".join(f"{k} ({v})" for k, v in sorted(inst.items(), key=lambda kv: -kv[1])),
            "countries": ",".join(sorted(oa.get(d["id"], {}).get("countries", {}))),
            "email_domains": " ".join(d["email_domains"]),
            "n_mentions": d["n_mentions"],
            "quote": (use[0] if use else (d["sentences"][0] if d["sentences"] else ""))[:400],
            "url": f"https://arxiv.org/abs/{d['id']}",
        })
    cols = ["id", "class", "companies", "institutions", "countries", "email_domains", "n_mentions", "quote", "url"]
    with open(LAB / "table.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    by = defaultdict(list)
    for r in rows:
        if r["class"] == "testbed" and r.get("companies"):
            for c in r["companies"].split("; "):
                by[c].append(r)
    with open(LAB / "orgs.md", "w") as fh:
        fh.write("# Testbed-tagged papers by company/lab (regex first pass; unreviewed)\n\n")
        for c, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            fh.write(f"## {c} ({len(rs)})\n")
            for r in rs:
                fh.write(f"- [{r['id']}]({r['url']}): {r['quote'][:200]}\n")
            fh.write("\n")
    print(len(rows), "rows;", sum(r["class"] == "testbed" for r in rows), "testbed-tagged;",
          sum(1 for r in rows if r["class"] == "testbed" and r.get("companies")), "with a company/lab")


if __name__ == "__main__":
    main()
