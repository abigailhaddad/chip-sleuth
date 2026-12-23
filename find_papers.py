"""Find candidate arXiv papers that print a chip name, using OpenAlex full-text search.

Usage: python3 find_papers.py        (needs OPENALEX_API_KEY in .env or the environment)

Writes reports/arxiv/candidates.csv. A candidate is NOT a confirmed hit: arxiv.py reads each paper.
OpenAlex does not hold the full text of every paper, so this cannot find everything.
"""
import chipnames
import csv
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
# Alternate names only. Real names (B200, GB200...) match thousands of ordinary papers.
TERMS = chipnames.WATCH + ["CF-NG-GBZZ3-O-L"]
# Terms that also mean other things must appear with a GPU word.
AMBIGUOUS = chipnames.AMBIGUOUS


def key():
    env = HERE / ".env"
    found = re.search(r"^OPENALEX_API_KEY=(\S+)", env.read_text(), re.M) if env.exists() else None
    return os.environ.get("OPENALEX_API_KEY") or found.group(1)


def arxiv_id(work):
    for loc in work.get("locations") or []:
        m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", f"{loc.get('landing_page_url')} {loc.get('pdf_url')}")
        if m:
            return m.group(1)
    m = re.search(r"arxiv\.(\d{4}\.\d{4,5})", (work.get("doi") or "").lower())
    return m.group(1) if m else None


def search(term):
    query = f'"{term}" AND (GPU OR NVIDIA)' if term in AMBIGUOUS else f'"{term}"'
    cursor, total = "*", 0
    while cursor:
        params = {"filter": f"fulltext.search:{query},from_publication_date:2025-01-01",
                  "per-page": 100, "cursor": cursor, "api_key": key(),
                  "select": "id,doi,title,publication_date,locations"}
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-script"}), timeout=90) as r:
                body = json.load(r)
        except urllib.error.HTTPError as err:  # never print the URL: it holds the key
            raise SystemExit(f"OpenAlex {err.code} on {term}: {err.read()[:300]!r}")
        total = body["meta"]["count"]
        yield total, body["results"]
        cursor = body["meta"].get("next_cursor") if body["results"] else None
        time.sleep(0.5)


def main():
    found = {}
    for term in TERMS:
        count, got = 0, 0
        for count, works in search(term):
            for w in works:
                pid = arxiv_id(w)
                if pid:
                    row = found.setdefault(pid, {"id": pid, "title": w["title"], "date": w["publication_date"], "terms": set()})
                    row["terms"].add(term)
                    got += 1
            if count > 3000:
                print(term, "too many matches to page through:", count)
                break
        print(f"{term}: {count} works match, {got} on arXiv", flush=True)
    out = HERE / "reports/arxiv/candidates.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, ["id", "date", "terms", "title"])
        w.writeheader()
        for row in sorted(found.values(), key=lambda r: r["date"], reverse=True):
            w.writerow({**row, "terms": " ".join(sorted(row["terms"]))})
    print(len(found), "candidate arXiv papers")


if __name__ == "__main__":
    main()
