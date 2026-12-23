"""Keep the counts behind the README's charts current, and redraw the charts.

Usage: python3 timeline.py [--draw]        --draw only redraws, from the saved counts

reports/timeline/names.csv   posts whose text says "NVIDIA <name>", by the month they were opened. Counted on GitHub; each run recounts the last two months.
reports/timeline/edits.csv   posts that lost a chip name: the first day it happened, and whether public_rule.py would list the post. Only ever added to.
entity_list.yaml             the Entity List, kept by entity_list.py
"""
import collections
import csv
import datetime as dt
import re
import sys
from pathlib import Path

import yaml

import chipnames
import public_preview as found

ROOT = Path(__file__).resolve().parent
DATA, CHARTS = ROOT / "reports/timeline", ROOT / "charts"
NAMES, EDITS = DATA / "names.csv", DATA / "edits.csv"
START = "2026-10-01"  # edits before this were only partly collected
INK, SOFT, GRID, SURFACE, BLUE, SECOND = "#191919", "#666666", "#e7e7e7", "#ffffff", "#257de0", "#f47230"


def read(path, key):
    if not path.exists():
        return {}
    with open(path) as f:
        return {tuple(r[k] for k in key): r for r in csv.DictReader(f)}


def write(path, rows, fields):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows[k] for k in sorted(rows))


def update_names():
    from first_seen import search
    rows, today = read(NAMES, ("name", "month")), dt.date.today()
    this = today.replace(day=1)
    last = (this - dt.timedelta(days=1)).replace(day=1)
    for n in chipnames.WATCH:
        for m in (last, this):
            end = (m + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
            c = search(f'"NVIDIA {n}" in:title,body created:{m}..{end}')["total_count"]
            rows[n, f"{m:%Y-%m}"] = {"name": n, "month": f"{m:%Y-%m}", "posts": c}
    write(NAMES, rows, ["name", "month", "posts"])


def update_edits():
    rows = read(EDITS, ("url",))
    got = [r for r in found.load() if r["edited"][:10] >= START and not found.is_bot(r["editor"] or r["author"] or "?")
           and "deleted" not in ((r["before"] or "").strip(), (r["after"] or "").strip())]
    listed = {url for _, _, _, url, _ in found.items(found.matches(got))}
    for r in sorted(got, key=lambda r: r["edited"]):
        old = rows.setdefault((r["url"],), {"url": r["url"], "day": r["edited"][:10], "listed_day": ""})
        old["day"] = min(old["day"], r["edited"][:10])
        if r["url"] in listed and not old["listed_day"]:
            old["listed_day"] = r["edited"][:10]
    write(EDITS, rows, ["url", "day", "listed_day"])


def axes(ax, title, sub=None):
    ax.set_facecolor(SURFACE)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=SOFT, length=0, labelsize=9)
    ax.set_title(title, loc="left", color=INK, fontsize=11, fontweight="bold", pad=22 if sub else 8)
    if sub:
        ax.text(0, 1.02, sub, transform=ax.transAxes, color=SOFT, fontsize=9, va="bottom")


def draw():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as md
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    CHARTS.mkdir(exist_ok=True)

    def save(fig, name, note):
        fig.text(0.01, 0.01, note, color=SOFT, fontsize=8, va="bottom")
        fig.savefig(CHARTS / name, dpi=150, facecolor=SURFACE, metadata={"Software": None})
        plt.close(fig)

    def dates(ax):
        loc = md.AutoDateLocator(minticks=3, maxticks=6)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(md.ConciseDateFormatter(loc, show_offset=False))
        ax.yaxis.set_major_locator(MaxNLocator(4, integer=True))
        ax.set_ylim(bottom=0)

    # 1. alternate names, running totals
    by = collections.defaultdict(dict)
    for (n, m), r in read(NAMES, ("name", "month")).items():
        by[n][m] = int(r["posts"])
    top = sorted((n for n in by if sum(by[n].values()) >= 10), key=lambda n: -sum(by[n].values()))[:8]
    months = sorted({m for n in top for m in by[n]})
    months = months[months.index(min(m for n in top for m, c in by[n].items() if c)):]
    cols = 4
    lines = -(-len(top) // cols)
    fig, grid = plt.subplots(lines, cols, figsize=(11, 2.6 * lines + 0.9), facecolor=SURFACE, sharex=True, squeeze=False)
    for ax in grid.flat[len(top):]:
        ax.set_visible(False)
    for ax, n in zip(grid.flat, top):
        total, ys = 0, []
        for m in months:
            total += by[n].get(m, 0)
            ys.append(total)
        ends = [min(dt.date.today(), (dt.date.fromisoformat(m + "-01") + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)) for m in months]
        ax.plot(ends, ys, color=BLUE, linewidth=2)
        axes(ax, f"{n}: {total:,}", f"said to mean {chipnames.MAPPING[n]}" if n in chipnames.MAPPING else "meaning unknown")
        dates(ax)
        ax.tick_params(labelbottom=True)
    fig.suptitle("GitHub posts naming each alternate chip name, running total by month opened", x=0.01, ha="left", color=INK, fontsize=13, fontweight="bold")
    fig.tight_layout(rect=(0, 0.04, 1, 0.98))
    save(fig, "names.png", f"Each panel has its own scale. Names with at least 10 posts. Counted through {max(months)}.")

    # 2. posts that lost a chip name, running totals
    rows = read(EDITS, ("url",)).values()
    first, last = dt.date.fromisoformat(START), max(dt.date.fromisoformat(r["day"]) for r in rows)
    days = [first + dt.timedelta(days=i) for i in range((last - first).days + 1)]
    fig, ax = plt.subplots(figsize=(11, 4.6), facecolor=SURFACE)
    for field, color, label in (("day", BLUE, "Lost a chip name"), ("listed_day", SECOND, "Would be listed in Chip watch")):
        c = collections.Counter(r[field] for r in rows if r[field])
        total, ys = 0, []
        for d in days:
            total += c[str(d)]
            ys.append(total)
        ax.plot(days, ys, color=color, linewidth=2, label=label)
        ax.annotate(f"{label}: {total:,}", (days[-1], ys[-1]), xytext=(8, 0), textcoords="offset points", va="center", color=INK, fontsize=9, annotation_clip=False)
    axes(ax, "GitHub posts that lost a chip name in an edit, running total")
    dates(ax)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    save(fig, "edits.png", f"Each post counted once, on the first day it happened (UTC). Bots left out. {START} to {last}.")

    # 3. the Entity List by year added
    d = yaml.load((ROOT / "entity_list.yaml").read_text(), yaml.CSafeLoader)
    years, undated = collections.Counter(), 0
    for e in d["entries"]:
        got = [int(y) for y in re.findall(r"\d{1,2}/\d{1,2}/(\d{2,4})", e["added"])]
        got = [y if y > 99 else 2000 + y if y < 90 else 1900 + y for y in got]
        if got:
            years[min(got)] += 1
        else:
            undated += 1
    xs = list(range(min(years), max(max(years), int(d["as_of"][:4])) + 1))
    fig, ax = plt.subplots(figsize=(11, 4.2), facecolor=SURFACE)
    ax.bar(xs, [years[x] for x in xs], color=BLUE, width=0.7)
    axes(ax, "Entries on Commerce's Entity List, by the year they were first added")
    ax.xaxis.set_major_locator(MaxNLocator(12, integer=True))
    for x in [x for x in xs if years[x] == max(years.values()) or x == xs[-1]]:
        ax.annotate(f"{years[x]:,}", (x, years[x]), xytext=(0, 3), textcoords="offset points", ha="center", color=INK, fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    save(fig, "entity_list.png", f"Only entries still on the list on {d['as_of']}. {undated} without a date and {len(d['not_yet_in_regulation'])} newer names not yet in the regulation text are left out.")


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    if "--draw" not in sys.argv:
        update_edits()
        update_names()
    draw()
