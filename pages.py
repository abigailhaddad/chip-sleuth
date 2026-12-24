"""Which GPU models do cloud companies' and universities' public pages name, and what changed? The pages are in pages.yaml.

Usage: python3 pages.py        show what each page names now
The text of each page is kept in reports/pages/, so git history holds every earlier version.
"""
import collections
import concurrent.futures as cf
import gzip
import html
import re
import urllib.error
import urllib.request
from pathlib import Path

import yaml

import chipnames

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "reports/pages"
SPELLED = {n[:-1] + n[-1].lower(): n for n in chipnames.WATCH if re.fullmatch(r"[A-Z]\d+[A-Z]", n)}  # Baidu writes H20z
GPU = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(sorted(map(re.escape, [*chipnames.WATCH, *chipnames.REAL, *SPELLED]), key=len, reverse=True))
                 + r"|[HAL](?:10|20|40|100|200|800)[A-Z]?|V100S?|T4|GH200|RTX ?PRO ?\d{4}|910[ABC]\d?|Hopper|Blackwell)(?![A-Za-z0-9])")


def names(text):
    """[every GPU model named, in our spelling]"""
    return [SPELLED.get(n, n) for n in GPU.findall(text)]


def read(page):
    """(text, error)"""
    try:
        req = urllib.request.Request(page["url"], headers={"User-Agent": "research-script"})
        for tries_left in (2, 1, 0):  # Baidu's site often times out once
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    raw = r.read()
                break
            except urllib.error.HTTPError:
                raise  # a refusal is not asked again
            except OSError:
                if not tries_left:
                    raise
        raw = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
        if "\0" in raw or raw.count("\ufffd") > 100:
            return None, "not readable as text"
    except Exception as err:
        return None, f"{type(err).__name__}: {str(err)[:80]}"
    raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</?(?:tr|p|div|li|h\d|br|table|section|ul|ol)\b[^>]*>", "\n", raw)
    lines = (" ".join(html.unescape(re.sub(r"<[^>]+>", " ", x)).split()) for x in raw.split("\n"))
    text = "\n".join(x for x in lines if x and not re.search(r"\S@\S+\.\w", x))  # staff contact lines are not kept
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
        named = lambda t: {x for x in t.split("\n") if page.get("rule") or GPU.search(x)}
        cut, new = named(old) - named(text), named(text) - named(old)
        gone, came = (sorted(set(names(a)) - set(names(b))) for a, b in ((old, text), (text, old)))
        if not (gone or came) and page.get("count"):  # a page that changes a name in one place and keeps it in another
            a, b = (collections.Counter(names(t)) for t in (old, text))
            gone, came = ([f"{n} ({a[n]} mentions before, {b[n]} now)" for n in sorted(a | b) if up(a[n], b[n])] for up in (lambda x, y: y < x, lambda x, y: y > x))
        if page.get("rule") and not (gone or came) and (cut or new):  # the rule may be a pattern, not a plain list
            came = ["changed lines (see below)"]
        if gone or came:  # a model name appeared or vanished; other edits stay in git history
            words = [x.split(" (")[0] for x in came if not x.startswith("changed")]
            words = [next((s for s, n in SPELLED.items() if n == w and w not in GPU.findall(text)), w) for w in words]  # as the page spells it
            yield {"title": f"{page['name']}: " + "; ".join(x for x in (gone and ("fewer mentions of " if "mentions" in gone[0] else "no longer names ") + ", ".join(gone), came and ("more mentions of " if "mentions" in came[0] else "" if came[0].startswith("changed") else "now names ") + ", ".join(came)) if x),
                   "url": page["url"], "facts": [], "routine": not (page.get("count") or page.get("rule")) and not any(n in chipnames.WATCH for n in gone + came), "save": [(page["url"], words)], "shots": [(page["url"], words[:1], "The page now")],
                   "quotes": [(label, "\n".join(sorted(ls))[:1500]) for label, ls in (("Lines gone", cut), ("Lines added", new)) if ls]}


if __name__ == "__main__":
    ps = yaml.safe_load((ROOT / "pages.yaml").read_text())
    with cf.ThreadPoolExecutor(6) as ex:
        for p, (t, e) in zip(ps, ex.map(read, ps)):
            print(p["id"], e or f"{len(t)} characters; names {sorted(set(names(t)))}")
