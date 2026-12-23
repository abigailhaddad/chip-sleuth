"""Keep entity_list.yaml current: Commerce's Entity List, from the regulation itself (eCFR, Supplement No. 4 to Part 744 of Title 15).

Usage: python3 entity_list.py

eCFR runs a day or more behind the Federal Register. Rules published after its date are listed under newer_rules, and the names Commerce has already
put in its own download (the Consolidated Screening List) but that are not in the regulation text yet are under not_yet_in_regulation.
"name" is cut from the entry by a simple rule and can be wrong; "entry" is the official text. Search "entry".
"""
import csv
import gzip
import html
import io
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parent / "entity_list.yaml"
API = "https://www.ecfr.gov/api/versioner/v1/"
CSL = "https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv"
FR = "https://www.federalregister.gov/api/v1/documents.json?"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-script", "Accept-Encoding": "gzip"})
    for wait in (10, 30, None):  # these sites sometimes answer 503 for a few seconds
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            break
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)
    return (gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data).decode("utf-8", "replace")


def text(cell):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).split()).replace(" ,", ",").replace(" ;", ";")


def name(entry):
    """The start of the entry, up to its aliases or address."""
    n = re.split(r",? (?:a\.k\.a\.|f\.k\.a\.|also known as|the following)|[;:(]", entry)[0]
    parts = n.split(", ")
    keep = [parts[0]]
    for p in parts[1:]:
        if not re.match(r"(?i)(co|ltd|inc|llc|corp|limited|gmbh|s\.?a|l\.?l\.?c|pte|pvt|jsc|b\.?v|fzco?|fze|llp|plc|sdn|bhd)\b", p):
            break
        keep.append(p)
    return ", ".join(keep).rstrip(" ,.") + ("." if keep[-1].rstrip(" ,").endswith(("Ltd.", "Inc.", "Co.", "Corp.")) else "")


def parse(xml):
    """([entries], [rows skipped])"""
    out, skipped, country = [], [], None
    for row in re.findall(r"<TR>(.*?)</TR>", xml, re.S):
        cells = [text(c) for c in re.findall(r"<TD[^>]*>(.*?)</TD>", row, re.S)]
        if not cells:
            continue  # the header row
        if cells[0]:
            country = re.sub(r"'S\b", "'s", cells[0].title())
        if len(cells) < 5 or not cells[1]:
            if any(cells[1:]) or len(cells) < 5:
                skipped.append(" | ".join(cells)[:200])
            continue
        out.append({"name": name(cells[1]), "country": country, "added": cells[4], "entry": cells[1], "license_requirement": cells[2], "review": cells[3]})
    return out, skipped


def newer(date):
    q = [("conditions[agencies][]", "industry-and-security-bureau"), ("conditions[term]", '"Entity List"'), ("conditions[type][]", "RULE"),
         ("conditions[publication_date][gte]", date), ("per_page", "50"), ("order", "newest")] + [("fields[]", f) for f in ("title", "publication_date", "effective_on", "html_url", "document_number", "abstract")]
    got = json.loads(get(FR + urllib.parse.urlencode(q)))
    return [{"title": r["title"], "published": r["publication_date"], "effective": r["effective_on"], "url": r["html_url"], "abstract": r["abstract"]}
            for r in got.get("results", []) if "entity list" in (r["title"] + (r["abstract"] or "")).lower() and r["publication_date"] > date]


def undated(entries):
    """Entries in Commerce's download with no date yet and no match in the regulation text. New ones arrive there without a date."""
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    have = "|".join(norm(e["entry"]) for e in entries)
    rows = [r for r in csv.DictReader(io.StringIO(get(CSL))) if r["source"].startswith("Entity List")]
    if len(rows) < 3000:
        raise RuntimeError(f"only {len(rows)} Entity List rows in the screening list")
    return [{"name": r["name"], "addresses": r["addresses"], "federal_register_notice": r["federal_register_notice"]}
            for r in rows if not r["start_date"] and norm(r["name"]) not in have]


def update():
    """Refresh the file. Returns (new entries, gone entries, rules newer than the list)."""
    title = next(t for t in json.loads(get(API + "titles.json"))["titles"] if t["number"] == 15)
    date = title["up_to_date_as_of"]
    xml = get(f"{API}full/{date}/title-15.xml?" + urllib.parse.urlencode({"part": "744", "appendix": "Supplement No. 4 to Part 744"}))
    entries, skipped = parse(xml)
    old = yaml.load(OUT.read_text(), yaml.CSafeLoader) if OUT.exists() else None
    if len(entries) < 0.9 * (len(old["entries"]) if old else 3000):
        raise RuntimeError(f"only {len(entries)} entries read; the file was not changed")
    rules = newer(date)
    data = {"as_of": date, "source": f"https://www.ecfr.gov/on/{date}/title-15/part-744/appendix-Supplement%20No.%204%20to%20Part%20744",
            "count": len(entries), "rows_not_read": skipped, "newer_rules": rules, "not_yet_in_regulation": undated(entries), "entries": entries}
    head = "# Commerce's Entity List. Written by entity_list.py; do not edit. newer_rules: published after as_of, so their changes are not in entries; see not_yet_in_regulation.\n"
    OUT.write_text(head + yaml.dump(data, Dumper=yaml.CSafeDumper, sort_keys=False, allow_unicode=True, width=1000))
    key = lambda e: (e["country"], e["entry"])
    a, b = ({key(e): e for e in d["entries"]} if d else {} for d in (old, data))
    return ([b[k] for k in b if k not in a] if old else []), [a[k] for k in a if k not in b], rules


if __name__ == "__main__":
    new, gone, rules = update()
    d = yaml.load(OUT.read_text(), yaml.CSafeLoader)
    print(f"{d['count']} entries as of {d['as_of']}; {len(new)} new, {len(gone)} gone; {len(d['rows_not_read'])} rows not read; {len(rules)} newer rules, {len(d['not_yet_in_regulation'])} names not in the regulation yet")
