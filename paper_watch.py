"""Have tracked arXiv papers lost a chip name in a later version?

Usage: python3 paper_watch.py

Tracks every paper in reports/arxiv/papers.csv, every candidate already read (seen.txt, so that a paper whose
newest version has no name is still compared with its first) and reports/arxiv/watch.txt, 15 seconds apart. Compares the newest version with version 1 the first time, then with the last
version seen. Keeps reports/arxiv/removed.csv and removed.md (date of the first version without the name,
title, authors, affiliations as printed) and prints new losses.
"""
import csv
import datetime
import json
import re

import arxiv

# Real names count here too: the point is what disappeared between versions.
ANY = re.compile(r"\b(L20[ABCDXYZ]|B30Z|B20Z|H20[DGZ]|M403|GB200|GB300|B200|B300|H200|H800|H100|CF-NG-[A-Z0-9-]+)\b")
RULES = 2  # raise this when ANY changes: every paper is then compared from version 1 again


def names(pid):
    text, _ = arxiv.paper_text(pid)
    return None if text is None else sorted(set(ANY.findall(text)))


FIELDS = "id names_dropped had_it_in had_it_dated dropped_in dropped_dated title authors affiliations email_domains url".split()


def versions(page):
    """{version number: submission date} from an abstract page."""
    out = {}
    for n, date in re.findall(r"\[v(\d+)\]\s*(?:</a>)?\s*(?:</strong>)?\s*\w{3}, (\d{1,2} \w{3} \d{4})", page):
        out[int(n)] = datetime.datetime.strptime(date, "%d %b %Y").date().isoformat()
    return out


def read(pid, v):
    text, block = arxiv.paper_text(f"{pid}v{v}")
    return (None, "", []) if text is None else (sorted(set(ANY.findall(text))), block,
                                               sorted(set(re.findall(r"[@}]\s?([\w-]+(?:\.[\w-]+)+)", text[:4000]))))


def drop_row(pid, dates, last_read):
    """Walk the versions to find the first one that lost a name. None if nothing was lost."""
    had = None
    for v in sorted(dates):
        names, block, domains = last_read.get(v) or read(pid, v)
        if names is None:  # withdrawn, or no text to read
            continue
        if had and set(had[1]) - set(names):
            title, authors = arxiv.meta(pid)
            return {"id": pid, "names_dropped": " ".join(sorted(set(had[1]) - set(names))),
                    "had_it_in": f"v{had[0]}", "had_it_dated": dates[had[0]], "dropped_in": f"v{v}",
                    "dropped_dated": dates[v], "title": title, "authors": authors,
                    "affiliations": re.sub(r"\s+", " ", had[2])[:600], "email_domains": " ".join(had[3]),
                    "url": f"https://arxiv.org/abs/{pid}"}
        if names:
            had = (v, names, block, domains)
    return None


def write_table(rows):
    with open(arxiv.OUT / "removed.csv", "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    lines = ["# Papers that dropped a chip name", "",
             "Only tracked papers are checked. A dropped name can have an ordinary reason.",
             "Affiliations are as printed in the last version that had the name.", "",
             "| Paper | Dropped | Gone as of | Title | Authors | Affiliations / email domains |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        cell = lambda t: str(t).replace("|", "/")
        lines.append(f"| [{r['id']}]({r['url']}) | {r['names_dropped']} | {r['dropped_dated']} ({r['dropped_in']}) | "
                     f"{cell(r['title'])} | {cell(r['authors'])} | {cell(r['affiliations'][:250])} {cell(r['email_domains'])} |")
    (arxiv.OUT / "removed.md").write_text("\n".join(lines) + "\n")


def main():
    ids = set()
    csv_path, extra = arxiv.OUT / "papers.csv", arxiv.OUT / "watch.txt"
    if csv_path.exists():
        ids |= {r["id"] for r in csv.DictReader(open(csv_path))}
    for more in (extra, arxiv.OUT / "seen.txt"):
        if more.exists():
            ids |= set(re.findall(r"^\d{4}\.\d{4,5}", more.read_text(), re.M))
    state_path, table_path = arxiv.OUT / "versions.json", arxiv.OUT / "removed.csv"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    table = {r["id"]: r for r in csv.DictReader(open(table_path))} if table_path.exists() else {}
    losses = []
    for pid in sorted(ids):
        page = (arxiv.get(f"https://arxiv.org/abs/{pid}") or b"").decode("utf-8", "replace")
        dates = versions(page)
        if not dates:
            continue
        latest, old = max(dates), state.get(pid)
        if old and old["version"] == latest and old.get("rules") == RULES:
            continue
        got = read(pid, latest)
        if got[0] is None:
            continue
        if pid not in table and latest > 1:
            row = drop_row(pid, dates, {latest: got})
            if row:
                table[pid] = row
                losses.append(f"- `arxiv.org/abs/{pid}`: {row['names_dropped']} gone as of "
                              f"{row['dropped_in']}, {row['dropped_dated']}: {row['title']}")
                write_table(sorted(table.values(), key=lambda r: r["dropped_dated"]))
        state[pid] = {"version": latest, "names": got[0], "rules": RULES}
        state_path.write_text(json.dumps(state, indent=1, sort_keys=True))
    print(len(ids), "papers tracked;", len(losses), "newly lost a name")
    print("\n".join(losses))
    return losses


if __name__ == "__main__":
    main()
