"""Wayback Machine queue for post_watch.py: save a page, open the archived copy, and check the text we need is in it.

queue.json: {url: {need: [texts], title, copy, status, tries, reported}}
  ok       opened, and every needed text is there (or, if none was asked for, it opened)
  missing  saved and opened, but a needed text is not in the copy (GitHub folds long changes, for example)
  pending  not saved yet, or the copy could not be opened
Anything not ok is tried again by later runs, up to MAX_TRIES times, and then named in the next email.
"""
import concurrent.futures as cf
import datetime as dt
import gzip
import html
import json
import re
import time
import urllib.error
import urllib.request

from common import CLOUD, WATCH_DIR

PATH = WATCH_DIR / "queue.json"
AGAIN = "trying again a few times a day" if CLOUD else "trying again hourly"
MAX_TRIES = {"pending": 12, "missing": 3}  # a copy that opens but lacks the text rarely gets better
AGENT = {"User-Agent": "research-script"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def save(url):
    """Ask for a new copy. Returns its address, or None."""
    try:
        urllib.request.build_opener(NoRedirect).open(urllib.request.Request("https://web.archive.org/save/" + url, headers=AGENT), timeout=90)
    except urllib.error.HTTPError as err:
        to = err.headers.get("Location") or ""
        if err.code in (301, 302) and re.search(r"/web/\d{14}/", to):
            return to
    except OSError:
        pass
    return None


def absent(body, need):
    """The needed texts that are not in a page, looking at both the raw page and its visible text."""
    raw = html.unescape(body.decode("utf-8", "replace"))
    seen = raw + "\n" + re.sub(r"\s+", " ", re.sub(r"<[^>]*>", "", raw))
    return [n for n in need if n not in seen]


def check(copy, need):
    """ok, missing or pending, from opening the archived copy exactly as it was stored (id_)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(re.sub(r"/web/(\d{14})/", r"/web/\1id_/", copy), headers=AGENT), timeout=60) as r:
            body = r.read()
    except OSError:
        return "pending"
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    if not body:
        return "pending"
    return "missing" if absent(body, need) else "ok"


def attempt(url, rec):
    rec = dict(rec, tries=rec["tries"] + 1)
    if not rec["copy"] or rec["status"] == "missing":
        rec["copy"] = save(url) or rec["copy"]
        time.sleep(5)
    if rec["copy"]:
        rec["status"] = check(rec["copy"], rec["need"])
        if rec["status"] == "pending" and rec["tries"] % 3 == 0:
            rec["copy"] = None  # this copy will not open: ask for a new one next time
    return rec


def load():
    return json.loads(PATH.read_text()) if PATH.exists() else {}


def store(queue):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(queue, indent=1))
    tmp.replace(PATH)


def add(items):
    """items: [(url, [needed texts], title)]"""
    queue = load()
    for url, need, title in items:
        rec = queue.get(url)
        if rec and rec["copy"] and rec["copy"].split("/web/")[1][:8] < f"{dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1):%Y%m%d}":
            rec = None  # an old copy: the page may have changed since, so take a new one
        if not rec or set(need) - set(rec["need"]):
            queue[url] = {"need": sorted(set(need) | set(rec["need"] if rec else [])), "title": title, "copy": rec and rec["copy"],
                          "status": "pending", "tries": 0, "reported": False}
    store(queue)


def waiting(queue):
    return [u for u, r in queue.items() if r["status"] != "ok" and r["tries"] < MAX_TRIES[r["status"]]]


def run(seconds, rounds=3, only=None):
    """Work through the queue, two pages at a time, for about this long. What is left stays queued."""
    queue, end = load(), time.time() + seconds
    for n in range(rounds):
        todo = [u for u in waiting(queue) if only is None or u in only]
        if not todo or time.time() > end:
            break
        if n:
            time.sleep(min(30, max(0, end - time.time())))
        with cf.ThreadPoolExecutor(2) as pool:
            jobs = {pool.submit(lambda u: attempt(u, queue[u]) if time.time() < end else None, u): u for u in todo}
            for job in cf.as_completed(jobs):
                if job.result():
                    queue[jobs[job]] = job.result()
                    store(queue)
    return queue


def describe(rec):
    if rec["status"] == "ok":
        return "opened and checked" + (f"; contains {', '.join(rec['need'])}" if rec["need"] else "")
    if rec["status"] == "missing":
        return f"saved, but the copy does not show all of: {', '.join(rec['need'])}"
    return ("saved, but the copy has not opened yet; " if rec["copy"] else "not saved yet; ") + AGAIN


def gave_up(queue):
    return {u: r for u, r in queue.items() if r["status"] != "ok" and r["tries"] >= MAX_TRIES[r["status"]] and not r["reported"]}


def finished_late(queue):
    """Pages an earlier email listed as unfinished that are fine now."""
    return {u: r for u, r in queue.items() if r["status"] == "ok" and r.get("told_unfinished")}
