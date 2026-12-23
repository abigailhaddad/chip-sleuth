"""The last part of the owner's copy of the Chip watch issue: findings that could be a post, each with its sources and screenshots.
Subscribers never get it. Screenshots go to reports/issues/WEEK/, taken logged out; a picture that is already there is kept."""
import csv
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

import chipnames
import evidence

RECORD = 10  # a monthly high needs at least this many posts


def around_box(im, above=260, below=900):
    """The banner plus the part around the first red box, for pictures too tall to post."""
    if im.height <= 1500:
        return im
    small = im.convert("RGB")
    px, W = small.load(), im.width
    banner = next((y for y in range(im.height) if sum(abs(a - b) for a, b in zip(px[W - 5, y], px[W - 5, 2])) > 12), 0)
    red = lambda p: p[0] > 190 and p[1] < 50 and p[2] < 50
    first = next((y for y in range(banner, im.height) if sum(red(px[x, y]) for x in range(0, W, 2)) >= 15), None)
    if first is None:
        return im
    lo = max(banner, first - above)
    hi = min(im.height, lo + above + below)
    from PIL import Image
    out = Image.new("RGB", (W, banner + hi - lo), "white")
    out.paste(small.crop((0, 0, W, banner)), (0, 0))
    out.paste(small.crop((0, lo, W, hi)), (0, banner))
    return out


def picture(folder, name, take):
    """Path of a JPEG made by take(temporary folder) -> PNG path or None."""
    out = folder / f"{name}.jpg"
    if not out.exists():
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            try:
                png = take(Path(tmp))
            except (subprocess.TimeoutExpired, OSError):
                png = None
            if not png:
                return None
            folder.mkdir(parents=True, exist_ok=True)
            im = around_box(Image.open(png).convert("RGB"))
            if im.width > 1800:
                im = im.resize((1800, im.height * 1800 // im.width))
            im.save(out, "JPEG", quality=85)
    return out


def dialog(p):
    def take(tmp):
        (tmp / "events.jsonl").write_text(json.dumps({"url": p["url"], "editor": p["who"], "edited": p["when"], "removed": p["names"]}) + "\n")
        subprocess.run([sys.executable, str(evidence.HERE / "edit_dialogs.py"), str(tmp / "events.jsonl"), str(tmp)], capture_output=True, timeout=240)
        return next(iter(sorted(tmp.glob("*.png"))), None)
    return take


def boxed(url, texts):
    return lambda tmp: (evidence.boxshot((url, texts, "", tmp / "shot.png")) or [None])[0]


def records(path=evidence.HERE / "reports/timeline/names.csv"):
    """[(name, this month, its posts, best earlier month, its posts)] for names at a monthly high."""
    by = {}
    for r in csv.DictReader(open(path)):
        by.setdefault(r["name"], {})[r["month"]] = int(r["posts"])
    out, now = [], max(m for v in by.values() for m in v)
    for n, v in by.items():
        before = {m: c for m, c in v.items() if m < now}
        if before and v.get(now, 0) >= RECORD and v[now] > max(before.values()):
            best = max(before, key=before.get)
            out.append((n, now, v[now], best, before[best]))
    return sorted(out, key=lambda r: -r[2])


def ideas(lo, hi, posts, files):
    """[(title, [fact lines], [(link text, url)], [(picture name, take, caption, url)])]"""
    import public_issue as pi
    t = pi.T["mine"]
    if big := pi.main_burst(posts):
        every = [p for b in big for p in b]
        title = t["burst"]["one" if len(big) == 1 else "many"].format(who=pi.number(len(big)).capitalize(), n=len(every), time=pi.lasted(every))
        shown = [pi.example(b) for b in big[:3]]
        yield (title, [evidence.account(b[0]["who"]) + ". " + t["burst_one"].format(n=len(b), time=pi.lasted(b)) for b in big],
               [(pi.short(p["url"]), p["url"]) for p in shown], [(f"burst-{i + 1}", dialog(p), pi.short(p["url"]), p["url"]) for i, p in enumerate(shown)])
    own = {}
    for p in posts:
        if p["url"].split("/")[3].lower() == "nvidia" and pi.group(p) != "history":
            own.setdefault((p["url"].split("/")[4], pi.group(p)), []).append(p)
    for (repo, kind), some in own.items():
        pairs = pi.listed({pi.T["swap"].format(name=n, chip=chipnames.MAPPING[n]) for p in some for n in p["match"]["name"]}) if kind == "swapped" else ""
        p = pi.example(some)
        yield (t["nvidia_" + kind].format(repo=repo, pairs=pairs, names=pi.listed({n for x in some for n in x["names"]}), n=pi.some_of("count_posts", len(some))),
               [evidence.account(w) for w in sorted({x["who"] for x in some})[:3]], [(pi.short(x["url"]), x["url"]) for x in some[:5]],
               [(f"nvidia-{repo}-{kind}", dialog(p), pi.short(p["url"]), p["url"])])
    for c in files:
        url = f"https://github.com/{c['repo']}/commit/{c['sha']}"
        names = pi.listed({n for x in c["matches"] + c["dropped"] for n in x["name"]})
        yield (t["files"].format(names=names, repo=c["repo"]), [t["files_fact"].format(lines=len(c["matches"]), dropped=len(c["dropped"]))], [(c["sha"][:8], url)],
               [(f"commit-{c['sha'][:8]}", boxed(url, [(c["matches"] or c["dropped"])[0]["name"][0]]), c["sha"][:8], url)])
    for p in posts:
        if pi.group(p) == "history":
            m = p["match"]
            yield (t["history"].format(account=p["who"], deleted=m["deleted"], versions=m["versions"], names=pi.listed(p["names"])), [evidence.account(p["who"])], [(pi.short(p["url"]), p["url"])], [])


def govinfo(r):
    """The Government Publishing Office's copy of a rule: federalregister.gov does not allow automated visits to its pages."""
    return f"https://www.govinfo.gov/content/pkg/FR-{r['published']}/html/{r['url'].split('/')[-2]}.htm"


def official(lo, notes):
    import official as records_
    import public_issue as pi
    t = pi.T["mine"]
    try:
        d = yaml.load((evidence.HERE / "entity_list.yaml").read_text(), yaml.CSafeLoader)
        for r in d["newer_rules"]:
            if str(r["published"]) >= str(lo):
                yield (t["rule"].format(title=r["title"]), [t["rule_fact"].format(published=r["published"], effective=r["effective"]), r["abstract"] or ""], [("Federal Register", r["url"])],
                       [("rule-" + r["url"].split("/")[-2], boxed(govinfo(r), [r["title"][:40]]), "official copy on govinfo.gov", govinfo(r))])
        gaps = []
        for r in records_.doj(str(lo), gaps)[0]:
            yield (t["doj"].format(title=r["title"]), [t["doj_fact"].format(day=r["day"])], [("justice.gov", r["url"])], [(f"doj-{r['day']}-" + re.sub(r"\W+", "-", r["title"])[:30], boxed(r["url"], [r["title"]]), "justice.gov", r["url"])])
        notes += gaps
    except Exception as err:  # her section must not stop the issue
        notes.append(t["not_checked"].format(what="Commerce and Justice Department records", error=type(err).__name__))


def section(lo, hi, posts, files):
    import public_issue as pi
    t, notes, folder = pi.T["mine"], [], pi.PAGES / str(lo)
    out = ["---", f"## {t['heading']}", t["note"]]
    found = [*ideas(lo, hi, posts, files), *official(lo, notes)]
    for title, facts, links, shots in found:
        lines = [evidence.md(" ".join(f.split())) for f in facts if f]
        bits = [pi.anchor(u, x) for x, u in links]
        for name, take, caption, url in shots:
            path = picture(folder, name, take)
            if path:
                bits.append(pi.anchor(evidence.REPO_FILES + str(path.relative_to(evidence.HERE)), t["screenshot"].format(what=caption)))
            else:
                notes.append(t["no_shot"].format(url=url))
        out.append(f"### {evidence.md(title)}")
        out.append("\n".join(f"- {x}" for x in [*lines, " · ".join(bits)]))
    if high := records():
        out.append("### " + evidence.md(t["record"].format(names=pi.listed(r[0] for r in high))))
        month = lambda m: f"{dt.date.fromisoformat(m + '-01'):%B %Y}"
        out.append("\n".join([f"- {evidence.md(t['record_fact'].format(name=n, n=c, month=month(now), before=month(best), m=k))}" for n, now, c, best, k in high]
                             + [f"- {pi.anchor(evidence.REPO_FILES + 'charts/names.png', t['chart'])}"]))
    if not found and not high:
        out.append(t["none"])
    return "\n\n".join(out + [evidence.md(n) for n in notes])
