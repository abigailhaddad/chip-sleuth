"""Fetch each candidate paper (latest version, HTML else PDF text) and keep what an org-level table needs.

Input : data/research/hunt/ax_candidates.json  (id -> title; from an OpenAlex full-text search, NOT an enumeration)
Output: data/research/labs/raw/<id>.json  (author block, email domains, every sentence naming a Blackwell chip)
Resumes: skips ids already saved. arXiv allows one request per 15 s (arxiv.get enforces it), so ~1 h for 256.
A mention is not proof of use: the sentence may describe a spec table or related work. labs_build.py tags that.
"""
import json
import re
import sys
from pathlib import Path

import arxiv

ROOT = Path(__file__).resolve().parent
CAND = ROOT / "data/research/hunt/ax_candidates.json"
RAW = ROOT / "data/research/labs/raw"
CHIP = re.compile(r"\b(GB300|GB200|B300|B200|HGX B200|DGX B200)\b")
EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")


def sentences(text):
    return re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", text)


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    ids = sorted(json.load(open(CAND)), reverse=True)
    for n, pid in enumerate(ids):
        out = RAW / f"{pid}.json"
        if out.exists():
            continue
        try:
            text, block = arxiv.paper_text(pid)
        except OSError as e:
            print("FAIL", pid, e, flush=True)
            continue
        if not text:
            print("NO TEXT", pid, flush=True)
            out.write_text(json.dumps({"id": pid, "no_text": True}))
            continue
        hits = []
        for s in sentences(text):
            if CHIP.search(s):
                hits.append(s.strip()[:600])
        # first 4000 chars hold the title, authors, affiliations, abstract (HTML) or PDF header
        head = text[:4000]
        out.write_text(json.dumps({
            "id": pid,
            "author_block": block,
            "email_domains": sorted(set(EMAIL.findall(head + " " + block))),
            "head": head,
            "n_mentions": len(hits),
            "sentences": hits[:40],
        }, indent=1))
        print(n + 1, "of", len(ids), pid, len(hits), flush=True)


if __name__ == "__main__":
    sys.exit(main())
