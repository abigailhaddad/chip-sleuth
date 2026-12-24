"""GitHub issues that print both a chip name and the version of Linux the computer runs. Run daily.

Two searches: every alternate name beside the word "platform", and every mark in systems.yaml.
An issue counts when its own text has a line naming the chip as the GPU and a Linux version.
Writes reports/systems/posts.jsonl (only ever added to) and README.md. Exit 1 if a search failed.
"""
import collections
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml

import chipnames

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "reports/systems"
POSTS = FOLDER / "posts.jsonl"
MARKS = yaml.safe_load((ROOT / "systems.yaml").read_text())
OTHER = "another system"
ALTERNATE = sorted(chipnames.MAPPING)
REAL = ["H100", "H200", "B200", "B300", "GB200", "GB300"]  # listed only on a system in systems.yaml
CHIP = re.compile(r"(?im)^.*?(?:\b(?:GPU|accelerator|CUDA device)[^\n]{0,60}?|\|\s*\d+\s+)NVIDIA (" + "|".join(sorted(ALTERNATE + REAL, key=len, reverse=True)) + r")(?![A-Za-z0-9]).*$")
LINUX = re.compile(r"(?<![\w.])([3-6]\.\d+\.\d+-[\w.+]+(?:-[\w.+]+)*)")


def system(version):
    return next((m["name"] for m in MARKS if re.search(m["mark"], version)), OTHER)


def read(body):
    """(chip names, Linux version, line naming the chip) or None."""
    body = (body or "").replace("\r", "")
    chips = {m[1].upper(): " ".join(m[0].split())[:160] for m in reversed(list(CHIP.finditer(body)))}
    labelled = re.search(r"(?i)(?:platform|kernel|\bOS\b)[^\n]{0,40}?Linux[- ]\s?([3-6]\.\d+\.\d+-[\w.+-]+)", body)
    versions = ([labelled[1]] if labelled else []) + [v for v in LINUX.findall(body) if system(v) != OTHER]
    if not chips or not versions:
        return None
    version = re.sub(r"-(?:x86_64|aarch64)?-?with-.*$", "", next((v for v in versions if system(v) != OTHER), versions[0]))
    return chips, version


def search(q):
    items = []
    for page in range(1, 11):
        for wait in (20, 60, None):
            p = subprocess.run(["gh", "api", "-X", "GET", "search/issues", "-f", f"q={q} is:issue", "-f", "per_page=100", "-f", f"page={page}"], capture_output=True, text=True)
            if p.returncode == 0:
                break
            if wait is None:
                raise OSError(p.stderr.strip()[:200])
            time.sleep(wait)
        got = json.loads(p.stdout)
        items += got["items"]
        time.sleep(2.1)  # GitHub allows 30 searches a minute
        if page * 100 >= got["total_count"] or not got["items"]:
            break
    return items, got["total_count"]


def account(login):
    """A code for counting accounts without printing their names."""
    return hashlib.sha256(login.lower().encode()).hexdigest()[:10]


def note(name):
    """What to add after a system's name, such as that anyone can install it."""
    return next((m.get("note", "") for m in MARKS if m["name"] == name), "")


def rows_from(items, today, first):
    for i in items:
        if found := read(i["body"]):
            chips, version = found
            where = system(version)
            for chip, line in chips.items():
                if chip in ALTERNATE or where != OTHER:
                    yield {"url": i["html_url"], "created": i["created_at"][:10], "chip": chip, "version": version, "line": line, "seen": today, "first": first, "account": account(i["user"]["login"])}


def load():
    return [json.loads(x) for x in POSTS.read_text().splitlines()] if POSTS.exists() else []


def tally(rows, chips):
    """{system: number of issues} for issues naming any of these chips."""
    return collections.Counter({r["url"]: system(r["version"]) for r in rows if r["chip"] in chips}.values())


def page(rows):
    md = lambda s: re.sub(r"([\\`*_\[\]<>|#~])", r"\\\1", s)
    out = ["# Which system the chips run on",
           "GitHub issues whose text names the chip as the GPU and also prints the version of the Linux kernel, the core of the operating system. Some companies build their own kernel, and the version number shows it. The rest of the system can be something else, such as Ubuntu in a container. "
           "This does not show who owns or rents a computer or where it is, and anyone can install some of these systems. The text is what each author posted, and nobody has checked their hardware. "
           "Ordinary names such as H200 are listed only when the system is one in [systems.yaml](../../systems.yaml), so their counts cannot be used as shares."]
    for title, names in (("Alternate names", ALTERNATE), ("Ordinary names, on the listed systems only", REAL)):
        out.append(f"## {title}")
        table = ["| Name | Issues | Accounts | Kernel built for |", "|---|---|---|---|"]
        for n in names:
            if t := tally(rows, [n]):
                table.append(f"| {n}{f' (said to mean {chipnames.MAPPING[n]})' if n in chipnames.MAPPING else ''} | {sum(t.values())} | {len({r['account'] for r in rows if r['chip'] == n})} | {'; '.join(f'{k}: {v}' for k, v in t.most_common())} |")
        out.append("\n".join(table))
    out.append("## Every issue")
    out.append("\n".join(["| Date | Issue | Name | Kernel version |", "|---|---|---|---|"] + [
        f"| {r['created']} | [{md(r['url'][19:].replace('/issues/', ' '))}]({r['url']}) | {r['chip']} | {md(r['version'])} |" for r in sorted(rows, key=lambda r: (r["created"], r["url"], r["chip"]), reverse=True)]))
    return "\n\n".join(out) + "\n"


def main():
    rows, failed, today = load(), [], str(dt.date.today())
    first, have = not rows, {(r["url"], r["chip"]) for r in rows}
    for q in [] if "--page" in sys.argv else [f'"NVIDIA {n}" "platform"' for n in ALTERNATE] + [m["search"] + " NVIDIA" for m in MARKS]:
        try:
            items, total = search(q)
        except OSError as err:
            failed.append(q)
            print(q, "NOT CHECKED", err, file=sys.stderr)
            continue
        new = [r for r in rows_from(items, today, first) if (r["url"], r["chip"]) not in have]
        have |= {(r["url"], r["chip"]) for r in new}
        rows += new
        print(q, total, "issues,", len(items), "read,", len(new), "new", flush=True)
    FOLDER.mkdir(parents=True, exist_ok=True)
    POSTS.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (FOLDER / "README.md").write_text(page(rows))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
