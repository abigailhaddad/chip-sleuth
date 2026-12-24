"""GitHub issues where a GPU shows an ordinary NVIDIA name but more memory than that model has. Run daily.

chips.yaml catches odd names. This catches a real name on a different chip, such as an "H800" with 141 GB.
Reads tables printed by nvidia-smi, NVIDIA's own tool. Writes reports/memory/posts.jsonl (only ever added to)
and README.md. Exit 1 if a search failed.
"""
import collections
import datetime as dt
import json
import re
import sys
from pathlib import Path

import systems

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "reports/memory"
POSTS = FOLDER / "posts.jsonl"
# The most memory nvidia-smi shows for each model, in MiB, over all its versions. "H20-3e" is a different model
# from "H20" and really has 141 GB, so names are compared whole.
MOST = {"A100": 81920, "A800": 81920, "H100": 97871, "H800": 81559, "H20": 97871, "L20": 49140, "L40S": 49140, "H200": 143771, "B200": 183359}
SIZES = {97871: "H20, or a 96 GB H100", 143771: "H200", 183359: "B200"}  # searched for beside every smaller model
ROW = re.compile(r"\|\s*\d+\s+NVIDIA ([A-Z]+\d+[A-Za-z]*(?:-\w+)*)(?![\w-])[^\n]*\n[^\n]*?/\s*(\d{4,6})\s?MiB")
LIST = re.compile(r"NVIDIA ([A-Z]+\d+[A-Za-z]*(?:-\w+)*)(?![\w-])[^\n,|]{0,30},\s*(\d{4,6})\s?MiB")


def read(body):
    """{(name, MiB): line} for GPUs with over 5% more memory than their model has."""
    body = (body or "").replace("\r", "")
    return {(m[1], int(m[2])): " ".join(m[0].split())[:220] for rx in (ROW, LIST) for m in rx.finditer(body) if int(m[2]) > 1.05 * MOST.get(m[1], 10**9)}


def load():
    return [json.loads(x) for x in POSTS.read_text().splitlines()] if POSTS.exists() else []


def page(rows):
    out = ["# Ordinary names with too much memory",
           "GitHub issues where NVIDIA's own tool prints an ordinary model name but more memory than that model has. "
           "This can mean the name was changed, but a software fault or an edited post would look the same. "
           "The text is what each author posted, and nobody has checked their hardware. It does not show who owns a computer or where it is. "
           "Only these memory sizes are searched for: " + ", ".join(f"{k:,} MiB" for k in SIZES) + ". Pull requests and comments are not read.",
           "\n".join(["| Date | Issue | Name shown | Memory shown | Most that model has | Model with that much |", "|---|---|---|---|---|---|"] + [
               f"| {r['created']} | [{r['url'][19:].replace('/issues/', ' ')}]({r['url']}) | {r['name']} | {r['mib']:,} MiB | {MOST[r['name']]:,} MiB | {SIZES.get(r['mib'], 'not known')} |"
               for r in sorted(rows, key=lambda r: (r["created"], r["url"]), reverse=True)])]
    return "\n\n".join(out) + "\n"


def main():
    rows, failed, today = load(), [], str(dt.date.today())
    first, have = not rows, {(r["url"], r["name"], r["mib"]) for r in rows}
    for name, most in MOST.items():
        for size in (s for s in SIZES if s > 1.05 * most):
            q = f'"NVIDIA {name}" "{size}MiB"'
            try:
                items, total = systems.search(q)
            except OSError as err:
                failed.append(q)
                print(q, "NOT CHECKED", err, file=sys.stderr)
                continue
            new = [{"url": i["html_url"], "created": i["created_at"][:10], "name": n, "mib": mib, "line": line, "seen": today, "first": first}
                   for i in items for (n, mib), line in read(i["body"]).items() if (i["html_url"], n, mib) not in have]
            have |= {(r["url"], r["name"], r["mib"]) for r in new}
            rows += new
            print(q, total, "issues,", len(items), "read,", len(new), "new", flush=True)
    FOLDER.mkdir(parents=True, exist_ok=True)
    POSTS.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (FOLDER / "README.md").write_text(page(rows))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
