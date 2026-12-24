"""The last part of the owner's copy of the Chip watch issue: findings that could be a post, each with its sources and screenshots.
Subscribers never get it. Screenshots go to reports/issues/WEEK/, taken logged out; a picture that is already there is kept."""
import collections
import concurrent.futures as cf
import csv
import datetime as dt
import difflib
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


def around_box(im, above=260, below=560):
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


def close_up(take):
    """The same picture cut to the area right of and around the red box, so it can be read in an email."""
    def closer(tmp):
        from PIL import Image
        png = take(tmp)
        if not png:
            return None
        im = Image.open(png).convert("RGB")
        px = im.load()
        banner = next((y for y in range(im.height) if sum(abs(a - b) for a, b in zip(px[im.width - 5, y], px[im.width - 5, 2])) > 12), 0)
        red = [(x, y) for y in range(banner, im.height, 2) for x in range(0, im.width, 2) if px[x, y][0] > 190 and px[x, y][1] < 50 and px[x, y][2] < 50]
        if not red:
            return png
        left, top = max(0, min(x for x, _ in red) - 60), max(banner, min(y for _, y in red) - 60)
        w, h = min(1300, im.width - left), min(320, im.height - top)
        out = Image.new("RGB", (w, banner + h), "white")
        out.paste(im.crop((0, 0, w, banner)), (0, 0))
        out.paste(im.crop((left, top, left + w, top + h)), (0, banner))
        out.save(tmp / "close.png")
        return tmp / "close.png"
    return closer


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


REPEAT = re.compile(r"((?:NVIDIA )?GPU) ?/ ?\1\b|\bGPU \((?:NVIDIA )?GPU\b[^)\n]{0,30}\)")
LEFT = re.compile(r"\bBlackwell\b|\bSM_?103\b", re.I)


def profile(login, seen={}):
    """(has an affiliation, one line) from the account's public GitHub profile. The person's own name and email are left out."""
    if login not in seen:
        import public_issue as pi
        t = pi.T["mine"]
        u, _, err = evidence.gh(f"users/{login}")
        orgs, _, err2 = evidence.gh(f"users/{login}/orgs")
        if err or err2:
            return False, t["not_checked"].format(what=login, error=err or err2)
        bio = " ".join(re.sub(r"\S+@\S+\.\S+", "", u.get("bio") or "").split())
        parts = [u.get("company"), u.get("location") if u.get("location") != u.get("company") else None, t["says"].format(bio=bio) if bio else None,
                 t["org"].format(orgs=", ".join(o["login"] for o in orgs)) if orgs else None]
        told = bool(u.get("company") or orgs or re.search(r"\b(?:student|intern|university|phd|engineer at)\b|@ ?\w", bio, re.I))
        seen[login] = told, "; ".join(filter(None, parts)) if any(parts) else t["no_affiliation"]
    return seen[login]


def around(text, m, width=40):
    lo, hi = max(0, m.start() - width), min(len(text), m.end() + width)
    cut = text[lo:hi]
    cut = re.sub(r"^\S*\s", "", cut) if lo else cut
    return " ".join((re.sub(r"\s\S*$", "", cut) if hi < len(text) else cut).split())


def oddities(posts):
    """What the edits left behind, read from each post as it is now: a name replaced twice in a row, or a chip name gone while the chip's design is still named."""
    import public_issue as pi
    import public_preview as found
    t, o = pi.T["mine"], pi.T["odd"]
    some = [p for p in posts if pi.group(p) == "removed"]
    want = {p["url"] for p in some}
    old = {}
    for r in found.load():
        if r["url"] in want:
            old.setdefault((r["url"], r["edited"]), []).append(r["before"] or "")
    with cf.ThreadPoolExecutor(6) as pool:
        now = dict(zip([p["url"] for p in some], pool.map(lambda p: pi.body_now(p["url"])[0], some)))
    clean = lambda x, p: found.redact(x, (p["who"], p["author"]))
    repeat, left = [], []
    for p in some:
        text, before = now[p["url"]], "\n".join(old.get((p["url"], p["when"]), []))
        if (m := REPEAT.search(text)) and not REPEAT.search(before):
            line = next(l for l in text.splitlines() if REPEAT.search(l))
            was = difflib.get_close_matches(line, before.splitlines(), 1, 0.5)
            if was:
                repeat.append((len(line), p, line, was[0]))
        if set(p["names"]) & set(chipnames.BLACKWELL) and (m := LEFT.search(text)):
            left.append((p, m[0], around(text, m)))
    if repeat:
        _, p, line, was = min(repeat, key=lambda r: (r[0], r[1]["url"]))
        accounts = len({r[1]["who"] for r in repeat})
        yield {"public": (o["repeat"].format(before=clean(was.strip()[:120], p), after=clean(line.strip()[:120], p), n=pi.some_of("count_posts", len(repeat)), have=o["have"]["one" if len(repeat) == 1 else "many"]),
                          o["alt_edit"].format(what=pi.short(p["url"])))}, (t["repeat"].format(example=clean(line.strip()[:120], p)), [t["repeat_fact"].format(n=pi.some_of("count_posts", len(repeat)), accounts=pi.some_of("count_accounts", accounts), before=clean(was.strip()[:120], p))],
               [(pi.short(r[1]["url"]), r[1]["url"]) for r in sorted(repeat, key=lambda r: r[0])[:4]], [("repeat", dialog(p), pi.short(p["url"]), p["url"])])
    if left:
        word = collections.Counter(w for _, w, _ in left).most_common(1)[0][0]
        left = [x for x in left if x[1] == word]  # the count is for the word in the title
        p, word, example = left[0]
        yield {"public": (o["left"].format(n=pi.some_of("count_posts", len(left)), say=o["say"]["one" if len(left) == 1 else "many"], word=word), o["alt_left"].format(what=pi.short(p["url"]), word=word))}, (t["left"].format(word=word), [t["left_fact"].format(n=pi.some_of("count_posts", len(left)), example=clean(example, p))],
               [(pi.short(q["url"]), q["url"]) for q, _, _ in left[:4]], [("left", boxed(p["url"], [word]), pi.short(p["url"]), p["url"])])


def bare_accounts(files):
    """Accounts behind a commit whose only public repository of their own is a hello-world or the like. Only for the owner's copy: it says nothing about a chip."""
    import public_issue as pi
    t, o = pi.T["mine"], pi.T["odd"]
    for c in files:
        d, _, err = evidence.gh(f"repos/{c['repo']}/commits/{c['sha']}")
        who = None if err else (d.get("author") or {}).get("login")
        repos, more, err = evidence.gh(f"users/{who}/repos?per_page=100") if who else ([], None, "no account")
        own = [r for r in repos or [] if not r["fork"]]
        if err or more or len(own) != 1 or not re.fullmatch(r"(?i)(my-?)?(hello-?_?world|first-?repo(sitory)?|test|demo)", own[0]["name"]) or own[0]["size"] > 20:
            continue
        r, url = own[0], f"https://github.com/{who}?tab=repositories"
        text = o["hello"].format(repo=c["repo"].split("/")[1], name=r["name"], year=r["created_at"][:4])  # GitHub gives size 0 to anything under a kilobyte, so 0 is not "empty"
        text += o["hello_described"].format(about=r["description"]) if r["description"] else ""
        yield {"public": None}, (t["hello"].format(name=r["name"]), [text, f"{who}: {profile(who)[1]}"], [(who, url)], [("hello", close_up(boxed(url, [r["name"]])), who, url)])


def odd_finds(posts, files):
    """[(what subscribers read, the owner's version)], oddest first. Empty in a week with nothing odd."""
    found = [*oddities(posts), *bare_accounts(files)]
    order = {"repeat": 0, "hello": 1, "left": 2}
    return sorted(found, key=lambda f: order[f[1][3][0][0]])


def odd_one(lo, odd):
    """The one for subscribers, with its picture. None if there is none, or no picture could be taken."""
    import public_issue as pi
    for public, (_, _, links, shots) in odd:
        if not public["public"]:
            continue
        name, take, _, url = shots[0]
        if path := picture(pi.PAGES / str(lo), name, take):
            text, shows = public["public"]
            return pi.T["odd"]["heading"], evidence.md(text), pi.anchor(url, pi.T["odd"]["link"]) + ".", path, shows
    return None


def trend(lo, posts, files, path=evidence.HERE / "reports/timeline/names.csv"):
    """A year of monthly counts for the most used alternate name in this issue, if one is used enough to chart."""
    import public_issue as pi
    import timeline
    t = pi.T["trend"]
    seen = {n for p in posts for n in p["names"]} | {n for c in files for x in c["matches"] + c["dropped"] for n in x["name"]}
    by = {}
    for r in csv.DictReader(open(path)):
        if r["name"] in seen & set(chipnames.MAPPING):
            by.setdefault(r["name"], {})[r["month"]] = int(r["posts"])
    if not by:
        return None
    name = max(by, key=lambda n: sum(c for _, c in sorted(by[n].items())[-12:]))
    rows = sorted(by[name].items())[-12:]
    whole = [r for r in rows if r[0] < f"{dt.date.today():%Y-%m}"]
    if len(whole) < 7 or whole[-1][1] < RECORD:
        return None
    month = lambda m, f="%B %Y": dt.date.fromisoformat(m + "-01").strftime(f)
    text = t["text"].format(name=name, chip=chipnames.MAPPING[name], n=whole[-1][1], month=month(whole[-1][0]), m=whole[-6][1], before=month(whole[-6][0]))
    partial = len(rows) > len(whole)
    if partial:
        text += " " + t["so_far"].format(month=month(rows[-1][0], "%B"), n=rows[-1][1])
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6, 3.2), facecolor=timeline.SURFACE)
    bars = ax.bar(range(len(rows)), [n for _, n in rows], color=timeline.BLUE, width=0.7)
    if partial:
        bars[-1].set_alpha(0.45)
    timeline.axes(ax, t["title"].format(name=name))
    ax.set_xticks(range(len(rows)), [month(m, "%b") + (f"\n{m[:4]}" if i == 0 or m.endswith("-01") else "") + (f"\n{t['partial']}" if partial and i == len(rows) - 1 else "") for i, (m, _) in enumerate(rows)])
    for i in {rows.index(whole[-6]), len(whole) - 1, len(rows) - 1}:
        ax.annotate(f"{rows[i][1]:,}", (i, rows[i][1]), xytext=(0, 3), textcoords="offset points", ha="center", color=timeline.INK, fontsize=9)
    fig.tight_layout()
    out = pi.PAGES / str(lo) / "trend.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=timeline.SURFACE, metadata={"Software": None})
    plt.close(fig)
    return t["heading"].format(name=name), text, None, out, t["alt"].format(name=name, values=", ".join(f"{month(m)} {n}" for m, n in rows))


def commit_facts(c):
    import public_issue as pi
    d, _, err = evidence.gh(f"repos/{c['repo']}/commits/{c['sha']}")
    if err:
        return []
    text = re.sub(r"\n(?:co-authored-by|signed-off-by):.*", "", d["commit"]["message"], flags=re.I)
    who = (d.get("author") or {}).get("login")
    return [pi.T["mine"]["message"].format(message=" ".join(text.split())[:300])] + ([f"{who}: {profile(who)[1]}"] if who else [])


def affiliations(posts):
    import public_issue as pi
    t = pi.T["mine"]
    n = collections.Counter(p["who"] for p in posts)
    known = [(w, k, profile(w)[1]) for w, k in n.most_common() if profile(w)[0]]
    if known:
        yield (t["who"], [t["who_fact"].format(n=len(known), of=len(n)), *(t["did"].format(account=w, n=pi.some_of("count_posts", k), affiliation=a) for w, k, a in known)],
               [(w, f"https://github.com/{w}") for w, _, _ in known], [])


def ideas(lo, hi, posts, files):
    """[(title, [fact lines], [(link text, url)], [(picture name, take, caption, url)])]"""
    import public_issue as pi
    t = pi.T["mine"]
    if big := pi.main_burst(posts):
        every = [p for b in big for p in b]
        title = t["burst"]["one" if len(big) == 1 else "many"].format(who=pi.number(len(big)).capitalize(), n=len(every), time=pi.lasted(every))
        shown = [pi.example(b) for b in big[:3]]
        yield (title, [t["did"].format(account=b[0]["who"], n=t["burst_one"].format(n=len(b), time=pi.lasted(b)), affiliation=profile(b[0]["who"])[1]) for b in big],
               [(pi.short(p["url"]), p["url"]) for p in shown], [(f"burst-{i + 1}", dialog(p), pi.short(p["url"]), p["url"]) for i, p in enumerate(shown)])
    own = {}
    for p in posts:
        if p["url"].split("/")[3].lower() == "nvidia" and pi.group(p) != "history":
            own.setdefault((p["url"].split("/")[4], pi.group(p)), []).append(p)
    for (repo, kind), some in own.items():
        pairs = pi.listed({pi.T["swap"].format(name=n, chip=chipnames.MAPPING[n]) for p in some for n in p["match"]["name"]}) if kind == "swapped" else ""
        p = pi.example(some)
        yield (t["nvidia_" + kind].format(repo=repo, pairs=pairs, names=pi.listed({n for x in some for n in x["names"]}), n=pi.some_of("count_posts", len(some))),
               [f"{w}: {profile(w)[1]}" for w in sorted({x["who"] for x in some})[:3]], [(pi.short(x["url"]), x["url"]) for x in some[:5]],
               [(f"nvidia-{repo}-{kind}", dialog(p), pi.short(p["url"]), p["url"])])
    for c in files:
        url = f"https://github.com/{c['repo']}/commit/{c['sha']}"
        names = pi.listed({n for x in c["matches"] + c["dropped"] for n in x["name"]})
        yield (t["files"].format(names=names, repo=c["repo"]), [t["files_fact"].format(lines=len(c["matches"]), dropped=len(c["dropped"])), *commit_facts(c)], [(c["sha"][:8], url)],
               [(f"commit-{c['sha'][:8]}", boxed(url, [(c["matches"] or c["dropped"])[0]["name"][0]]), c["sha"][:8], url)])
    for p in posts:
        if pi.group(p) == "history":
            m = p["match"]
            yield (t["history"].format(account=p["who"], deleted=m["deleted"], versions=m["versions"], names=pi.listed(p["names"])), [f"{p['who']}: {profile(p['who'])[1]}"], [(pi.short(p["url"]), p["url"])], [])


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


def section(lo, hi, posts, files, odd):
    import public_issue as pi
    t, notes, folder = pi.T["mine"], [], pi.PAGES / str(lo)
    out = ["---", f"## {t['heading']}", t["note"]]
    found = [*(mine for _, mine in odd), *ideas(lo, hi, posts, files), *affiliations(posts), *official(lo, notes)]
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
