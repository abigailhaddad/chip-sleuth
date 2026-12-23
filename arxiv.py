"""Find arXiv papers that print one of the unusual Nvidia chip names.

Usage:
  python3 arxiv.py                 scan today's new papers in CATEGORIES
  python3 arxiv.py ID [ID ...]     scan these papers (e.g. 2612.25599)

Writes reports/arxiv/papers.csv (one row per paper with a hit) and reports/arxiv/seen.txt.
arXiv's robots.txt allows /list, /abs, /html and /pdf with a 15 second delay; this keeps to it.
A hit means the paper prints the name. It does not show where the machine is or who owns it.
"""
import chipnames
import csv
import html
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

CATEGORIES = "cs.AI cs.CL cs.CV cs.DC cs.LG cs.RO cs.SD eess.AS stat.ML".split()
# Plain L20 and H20 are real China-legal chips, so they are not listed.
NAMES = chipnames.regex(chipnames.WATCH, r"\bCF-NG-[A-Z0-9-]+\b")
GPU = re.compile(r"NVIDIA|GPU|CUDA|SM1?\d\d|GiB|\bGB\b", re.I)
OUT = Path(__file__).resolve().parent / "reports" / "arxiv"
FIELDS = "id title authors affiliation_block names quote url first_seen".split()
last_request = 0.0


def get(url):
    """Body of a page, or None if there is no such page. Waits 15 seconds between requests."""
    global last_request
    for attempt in range(4):
        time.sleep(max(0, 15 - (time.time() - last_request)))
        last_request = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "research-script"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            if err.code in (403, 429):
                sys.exit(f"arXiv refused {url} ({err.code}); stopping")
        except OSError:
            pass
        time.sleep(60 * (attempt + 1))
    raise OSError(f"could not fetch {url}")


def plain(markup):
    markup = re.sub(r"(?s)<(script|style|math)\b.*?</\1>", " ", markup)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def paper_text(pid):
    """(full text, author block) from the HTML version, else from the PDF."""
    page = get(f"https://arxiv.org/html/{pid}")
    if page:
        page = page.decode("utf-8", "replace")
        block = re.search(r'(?s)class="ltx_authors">(.*?)class="ltx_(?:abstract|section|para)', page)
        return plain(page), plain('<x class="' + block.group(1))[:1500] if block else ""
    pdf = get(f"https://arxiv.org/pdf/{pid}")
    if not pdf:
        return None, ""
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf)
        f.flush()
        text = subprocess.run(["pdftotext", f.name, "-"], capture_output=True, text=True, check=True).stdout
    head = text.split("Abstract")[0][:1500]
    return re.sub(r"\s+", " ", text), re.sub(r"\s+", " ", head)


def find(text):
    """Names used near a GPU word, so unrelated part numbers are skipped, and one quote."""
    names, quote = set(), ""
    for m in NAMES.finditer(text):
        around = text[max(0, m.start() - 150):m.end() + 150]
        if GPU.search(around):
            names.add(m.group(0))
            quote = quote or around
    return sorted(names), quote


def meta(pid):
    page = (get(f"https://arxiv.org/abs/{pid}") or b"").decode("utf-8", "replace")
    tags = re.findall(r'<meta name="citation_(title|author)" content="([^"]*)"', page)
    title = next((html.unescape(v) for k, v in tags if k == "title"), "")
    return title, "; ".join(html.unescape(v) for k, v in tags if k == "author")


def new_ids():
    ids = []
    for cat in CATEGORIES:
        page = (get(f"https://arxiv.org/list/{cat}/new") or b"").decode("utf-8", "replace")
        # The page lists new and cross-listed papers first, then replacements.
        ids += re.findall(r'href\s*=\s*"/abs/(\d{4}\.\d{4,5})', page)
    return list(dict.fromkeys(ids))


# Aliases for Blackwell chips (B200, B300, GB200, GB300), which may not be sold to China.
# L20A is left out: NVIDIA's own DCGM tool has listed an "L20A" (an ordinary L20 variant) since January 2024.
BLACKWELL = chipnames.BLACKWELL


def write_list():
    """papers.csv as short readable tables: confirmed papers only, Blackwell aliases first."""
    with open(OUT / "papers.csv") as f:
        rows = sorted({r["id"]: r for r in csv.DictReader(f)}.values(), key=lambda r: r["id"], reverse=True)
    top = [r for r in rows if any(n in BLACKWELL or n.startswith("CF-NG") for n in r["names"].split())]
    rest = [r for r in rows if r not in top]
    cell = lambda t, n: (t[:n] + "..." if len(t) > n else t).replace("|", "/")

    def table(group):
        return ["| Paper | Names | Title | Authors | Affiliations as printed |", "|---|---|---|---|---|"] + [
            f"| [{r['id']}]({r['url']}) | {r['names']} | {cell(r['title'], 90)} | {cell(r['authors'], 120)} | "
            f"{cell(r['affiliation_block'], 200)} |" for r in group]

    lines = ["# arXiv papers that print an alternate Nvidia chip name", "",
             "Each was read and the name found near a GPU word. Not every paper on arXiv can be searched.",
             "Printing a name does not show where the machine is or how it was obtained.", "",
             f"## Aliases for Blackwell chips ({len(top)} papers)", "", *table(top), "",
             f"## Other aliases, mostly older chips ({len(rest)} papers)", "",
             "Alibaba Cloud lists L20X in its own public documentation.", "", *table(rest)]
    (OUT / "papers.md").write_text("\n".join(lines) + "\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    seen_path, csv_path = OUT / "seen.txt", OUT / "papers.csv"
    seen = set(seen_path.read_text().split()) if seen_path.exists() else set()
    ids = sys.argv[1:] or [i for i in new_ids() if i not in seen]
    print(len(ids), "papers to read", flush=True)
    new_file = not csv_path.exists()
    unread, hits = [], 0
    with open(csv_path, "a", newline="") as out, open(seen_path, "a") as done:
        writer = csv.DictWriter(out, FIELDS)
        if new_file:
            writer.writeheader()
        for n, pid in enumerate(ids):
            try:
                text, block = paper_text(pid)
                if text is None:
                    unread.append(pid)
                    continue
                names, quote = find(text)
                if names:
                    title, authors = meta(pid)
                    writer.writerow({"id": pid, "title": title, "authors": authors,
                                     "affiliation_block": block, "names": " ".join(names),
                                     "quote": quote, "url": f"https://arxiv.org/abs/{pid}",
                                     "first_seen": time.strftime("%Y-%m-%d")})
                    out.flush()
                    hits += 1
            except (OSError, subprocess.CalledProcessError) as err:
                unread.append(pid)
                print(pid, "NOT READ:", err, flush=True)
                continue
            done.write(pid + "\n")
            done.flush()
            if not n % 50:
                print(n, "of", len(ids), "read,", hits, "hits", flush=True)
    write_list()
    print("done:", hits, "hits;", len(unread), "not read", *unread[:20])


if __name__ == "__main__":
    main()
