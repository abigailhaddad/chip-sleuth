"""What a public chip watch would say, built only from saved edits. Prints Markdown, or nothing at all if there is nothing to report.
Sends and publishes nothing.

Usage: python3 public_preview.py FROM TO [--every-match]     (UTC dates, both included)

public_rule.check decides whether an edit counts. Then, unless --every-match is given:
- a post that lost an alternate name (L20D, B30Z...) is listed on its own;
- a post that lost only a real name (B300...) is listed only if the same account did it in BURST or more posts that UTC day.
  One such edit by itself is usually ordinary rewording.
An account's burst is one item. No account names are printed, but the link to a post shows who wrote it.
"""
import collections
import glob
import gzip
import json
import re
import sys

import chipnames
import public_rule
from monitor import ALERT as BURST, BOTS

SOURCES = ["data/history/events.jsonl", "data/hourly/removals.jsonl", "reports/removals/*.jsonl.gz", "data/public_rule/fresh_edits/*.jsonl"]
COMMITS = ["data/post_watch/commits.jsonl", "reports/post_watch/commits.jsonl"]
DID = {"removed": "removed", "swapped": "replaced", "deleted": "deleted with its sentence", "history": "removed, and old versions deleted from the edit history,"}


def is_bot(login):
    return login in BOTS or login.endswith("[bot]") or login.lower() == "copilot"


def redact(text, logins=()):
    """Take out account names, email addresses and home folders. Cannot catch a person's name written as a plain word."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", text)
    text = re.sub(r"(?<![\w/])@[A-Za-z0-9][\w-]*(?:/[\w.-]+)?", "[account]", text)
    text = re.sub(r"(/(?:home|Users|data/home|mnt/home)/)[^/\s`'\"]+", r"\1[account]", text)
    text = re.sub(r"((?:github\.com|huggingface\.co|gist\.github\.com)/)([\w.-]+)", lambda m: m[0] if m[2].lower() in OWNERS else m[1] + "[account]", text)
    for who in filter(None, logins):
        text = re.sub(r"(?<![\w-])" + re.escape(who) + r"(?![\w-])", "[account]", text, flags=re.I)
    return text


OWNERS = {"orgs", "sgl-project", "vllm-project", "nvidia", "flashinfer-ai", "deepseek-ai", "inclusionai", "kvcache-ai", "tile-ai", "verl-project", "areal-project", "modelscope", "infermatrixlab", "x-gengroup", "qwenaudio", "fla-org", "openjiuwen-ai", "redai-studio", "interactive-active-ai"}


def cut(sentence, names, width=150):
    """The sentence, shortened around the first of the names."""
    at = next((m.start() for n in names if (m := re.search(re.escape(n), sentence))), 0)
    lo, hi = max(0, at - width), at + width
    return ("..." if lo else "") + sentence[lo:hi].strip() + ("..." if hi < len(sentence) else "")


def load():
    rows = {}
    for pattern in SOURCES:
        for path in sorted(glob.glob(pattern)):
            with (gzip.open if path.endswith("gz") else open)(path, "rt") as f:
                for r in map(json.loads, f):
                    rows.setdefault((r["url"], r["before"], r["after"], "history" in r), r)
    return list(rows.values())


def matches(rows):
    """{(account, day): {url: (names, first matching pair, time)}}"""
    out = collections.defaultdict(dict)
    for r in sorted(rows, key=lambda r: r["edited"]):
        who = r["editor"] or r["author"] or "?"
        if is_bot(who):
            continue
        if (r["after"] or "").strip() == "deleted" or (r["before"] or "").strip() == "deleted":
            continue  # GitHub's placeholder for a version deleted from the history, saved before tracker.py knew about it
        found = public_rule.check_history(r) if r.get("history") else public_rule.check(r["before"], r["after"])[0]
        if found:
            names = sorted({n for m in found for n in m["name"]})
            day = out[who, r["edited"][:10]]
            if r["url"] not in day or r.get("history"):  # deleted versions say more than the edit before them
                day[r["url"]] = (names, found[0], r["edited"], r["author"])
    return out


def items(found, every=False):
    for (who, day), posts in sorted(found.items(), key=lambda kv: kv[0][1]):
        burst = len(posts) >= BURST
        for url, got in posts.items():
            if burst or every or got[1]["kind"] == "history" or set(got[0]) & set(chipnames.WATCH):
                yield who, day, burst, url, got


def main():
    lo, hi = sys.argv[1:3]
    groups, files = collections.defaultdict(list), commits(lo, hi)
    for who, day, burst, url, got in items(matches([r for r in load() if lo <= r["edited"][:10] <= hi]), "--every-match" in sys.argv):
        groups[(day, who) if burst else (day, url)].append((url, got, who))
    if not groups and not files:
        print("nothing to report, so no issue", file=sys.stderr)
        return
    print(f"# Chip names changed in public GitHub posts and files, {lo} to {hi}\n")
    print("Each item is an edit that took out a chip name, or replaced an alternate name with the chip it is said to stand for, and left the rest "
          "of the sentence word for word, or a post whose old versions were deleted after a chip name was taken out. The items were found automatically, and an edit does not say why it was made.\n\n"
          "What an alternate name is said to stand for comes from Promontory Labs: https://promontorylabs.com/blog/chips-1/\n")
    for (day, _), posts in groups.items():
        names = sorted({n for _, g, _ in posts for n in g[0]})
        repo = lambda u: "/".join(u.split("/")[3:5])
        where = ", ".join(sorted({repo(u) for u, _, _ in posts}))
        print(f"## {day}: {', '.join(names)} {what(posts)} in {f'{len(posts)} posts by one account' if len(posts) > 1 else 'a post'} in {where}\n")
        for url, (gone, pair, when, author), who in posts[:3]:
            old, new = pair["before"], pair["after"]
            if pair["kind"] == "history":
                print(f"{when[11:16]} UTC, {url}\n\n{pair['deleted']} of {pair['versions']} versions of this post were deleted from its edit history. "
                      f"The post no longer has the name. The version from {pair['shown_in'][:10]}, which is still in the history, says:\n\n> {redact(cut(old, gone), (who, author))}\n")
                continue
            print(f"{when[11:16]} UTC, {url}\n\n> Before: {redact(cut(old, gone), (who, author))}\n>\n> After: {redact(new or "(sentence deleted)" if len(new) < 320 else after_cut(old, new, gone), (who, author))}\n")
        if len(posts) > 3:
            print(f"3 of {len(posts)} posts shown.\n")
    for c in files:
        names = sorted({n for m in c["matches"] for n in m["name"]} | {n for d in c["dropped"] for n in d["name"]})
        print(f"## {c['date'][:10]}: {', '.join(names)} taken out of files in {c['repo']}\n")
        print(f"{c['date'][11:16]} UTC, https://github.com/{c['repo']}/commit/{c['sha']}\n")
        for m in c["matches"][:3]:
            print(f"{m['path']}\n\n> Before: {redact(cut(m['before'], m['name']))}\n>\n> After: {redact(m['after'] if len(m['after']) < 320 else after_cut(m['before'], m['after'], m['name']))}\n")
        if len(c["matches"]) > 3:
            print(f"3 of {len(c['matches'])} changed lines shown.\n")
        if c["dropped"]:
            k = len(c["dropped"])
            print(f"The same commit deleted {k} file{'s' * (k != 1)} that contained {', '.join(sorted({n for d in c['dropped'] for n in d['name']}))}.\n")


def what(posts):
    """How the names went, from the first matching sentence of each post: 'replaced by H200', or 'taken out'."""
    kinds = {g[1]["kind"] for _, g, _ in posts}
    to = sorted({t for _, g, _ in posts for t in g[1].get("to", [])})
    return " or ".join(DID[k] + (f" by {', '.join(to)}" if k == "swapped" else "") for k in DID if k in kinds)


def commits(lo, hi):
    """Commits that post_watch.py saved because public_rule.check_commit passed them."""
    rows = {}
    for path in COMMITS:
        for r in map(json.loads, open(path) if glob.glob(path) else []):
            if lo <= r["date"][:10] <= hi:
                rows.setdefault(r["sha"], r)
    return sorted(rows.values(), key=lambda r: r["date"])


def after_cut(old, new, names, width=150):
    at = next((m.start() for n in names if (m := re.search(re.escape(n), old))), 0)
    lo = max(0, at - width)
    return ("..." if lo else "") + new[lo:at + width].strip() + ("..." if at + width < len(new) else "")


if __name__ == "__main__":
    main()
