"""Which GPU models do cloud companies' public pages name, and what changed? The pages are in pages.yaml.

Usage: python3 pages.py        show what each page names now
The text of each page is kept in reports/pages/, so git history holds every earlier version.
"""
import concurrent.futures as cf
import gzip
import html
import re
import urllib.request
from pathlib import Path

import yaml

import chipnames

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "reports/pages"
GPU = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(sorted(map(re.escape, chipnames.WATCH + chipnames.REAL), key=len, reverse=True))
                 + r"|[HAL](?:10|20|40|100|200|800)[A-Z]?|V100S?|T4|GH200|RTX ?PRO ?\d{4}|910[ABC]\d?)(?![A-Za-z0-9])")


def read(page):
    """(text, error)"""
    try:
        req = urllib.request.Request(page["url"], headers={"User-Agent": "research-script"})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
        raw = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
        if "\0" in raw or raw.count("\ufffd") > 100:
            return None, "not readable as text"
    except Exception as err:
        return None, f"{type(err).__name__}: {str(err)[:80]}"
    raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</?(?:tr|p|div|li|h\d|br|table|section|ul|ol)\b[^>]*>", "\n", raw)
    lines = (" ".join(html.unescape(re.sub(r"<[^>]+>", " ", x)).split()) for x in raw.split("\n"))
    text = "\n".join(x for x in lines if x)
    return (text, None) if len(text) > 500 else (None, "almost no text (the page may need a browser)")


def check(gaps):
    """Findings for post_watch.py. A page read for the first time only sets the starting point."""
    pages = yaml.safe_load((ROOT / "pages.yaml").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    with cf.ThreadPoolExecutor(6) as pool:
        got = list(pool.map(read, pages))
    for page, (text, err) in zip(pages, got):
        if err:
            gaps.append(f"{page['name']}: not read ({err})")
            continue
        path = OUT / f"{page['id']}.txt"
        old = path.read_text() if path.exists() else None
        path.write_text(text)
        if old is None:
            continue
        named = lambda t: {x for x in t.split("\n") if GPU.search(x)}
        cut, new = named(old) - named(text), named(text) - named(old)
        gone, came = (sorted(set(GPU.findall(a)) - set(GPU.findall(b))) for a, b in ((old, text), (text, old)))
        if gone or came:  # a model name appeared or vanished; other edits stay in git history
            yield {"title": f"{page['name']}: " + "; ".join(x for x in (gone and "no longer names " + ", ".join(gone), came and "now names " + ", ".join(came)) if x),
                   "url": page["url"], "facts": [], "routine": not any(n in chipnames.WATCH for n in came), "save": [(page["url"], came)], "shots": [(page["url"], came[:1], "The page now")],
                   "quotes": [(label, "\n".join(sorted(ls))[:1500]) for label, ls in (("Lines gone", cut), ("Lines added", new)) if ls]}


if __name__ == "__main__":
    ps = yaml.safe_load((ROOT / "pages.yaml").read_text())
    with cf.ThreadPoolExecutor(6) as ex:
        for p, (t, e) in zip(ps, ex.map(read, ps)):
            print(p["id"], e or f"{len(t)} characters; names {sorted(set(GPU.findall(t)))}")
