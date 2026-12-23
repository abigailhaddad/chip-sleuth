"""Build reports/report.html from the arXiv CSVs: one self-contained page.

Usage: python3 report.py
"""
import csv
import datetime as dt
from html import escape

import arxiv


def rows(name):
    path = arxiv.OUT / name
    if not path.exists():
        return []
    with open(path) as f:
        return list({r["id"]: r for r in csv.DictReader(f)}.values())


def cut(text, n):
    return escape(text[:n] + ("..." if len(text) > n else ""))


def table(head, body):
    if not body:
        return "<p>None.</p>"
    return ("<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in body) + "</table>")


def link(r):
    return f'<a href="https://arxiv.org/abs/{escape(r["id"])}">{escape(r["id"])}</a>'


def main():
    papers = sorted(rows("papers.csv"), key=lambda r: r["id"], reverse=True)
    top = [r for r in papers if any(n in arxiv.BLACKWELL or n.startswith("CF-NG") for n in r["names"].split())]
    rest = [r for r in papers if r not in top]
    dropped = sorted(rows("removed.csv"), key=lambda r: r["dropped_dated"], reverse=True)
    head = ["Paper", "Name", "Title", "Authors", "Affiliations as printed"]

    def body(group):
        return [[link(r), escape(r["names"]), cut(r["title"], 110), cut(r["authors"], 160),
                 cut(r["affiliation_block"], 220)] for r in group]

    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Chip names on arXiv</title><style>
body{{font:15px/1.45 system-ui,sans-serif;margin:24px;color:#1a1a1a}} h2{{margin-top:32px}}
table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #ccc;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#eef1f6}} td{{font-size:13px}} .note{{color:#555;max-width:70em}}</style></head><body>
<h1>Alternate Nvidia chip names in arXiv papers</h1>
<p class="note">Built {dt.date.today()}. Each paper was read and the name found near a GPU word. Not every paper on arXiv
can be searched, so this is not all of them. Printing a name does not show where the machine is or how it was obtained.</p>
<h2>Papers that later dropped a name ({len(dropped)})</h2>
<p class="note">Only tracked papers are checked. A dropped name can have an ordinary reason.</p>
{table(["Paper", "Dropped", "Gone as of", "Title", "Authors", "Affiliations / email domains"],
       [[link(r), escape(r["names_dropped"]), escape(r["dropped_dated"] + " (" + r["dropped_in"] + ")"), cut(r["title"], 110),
         cut(r["authors"], 160), cut(r["affiliations"], 220) + " " + escape(r["email_domains"])] for r in dropped])}
<h2>Aliases for Blackwell chips ({len(top)})</h2>
{table(head, body(top))}
<h2>Other aliases, mostly older chips ({len(rest)})</h2>
<p class="note">Many of these are ordinary uses. Alibaba Cloud lists L20X in its own public documentation.</p>
{table(head, body(rest))}
</body></html>"""
    (arxiv.OUT.parent / "report.html").write_text(page)


if __name__ == "__main__":
    main()
