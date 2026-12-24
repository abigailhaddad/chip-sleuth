"""Daily check of what the blog post covered and the hourly job does not look at. Emails only the owner.

Usage: python3 post_watch.py [--dry-run] [--force] [--no-send] [--replay owner/repo@sha]
It does its work once per UTC day; further runs that day only finish the Wayback copies. .github/workflows/post-watch.yml
runs it on GitHub, where the email is a Buttondown draft plus one test copy; hourly.py runs it on the Mac until data/post_watch/moved-to-github exists.
--no-send saves no state, and on the Mac sends nothing (on GitHub it still makes the draft and test copy, marked [Test]); --replay adds a known commit, for testing.

1. Commits that take alternate names out of files in FILE_REPOS (post edits are hourly.py's job).
2. New versions of the post's papers, plus every paper in reports/arxiv, that lost a chip name.
3. New arXiv papers printing an alternate name, and new China-affiliated papers naming a real Blackwell chip (added to 2).
4. Hugging Face model pages of HF_ORGS that lost a chip name.
5. Watched repos that went offline or came back.
6. Single edits that removed an alternate name (hourly.py emails only at 5+ posts by one account).
7. Files in FILE_REPOS that started naming an alternate name: a copy is kept in added/ and on the Wayback Machine, in case it is taken out later.
8. Accounts that deleted old versions of MANY_DELETED or more posts from GitHub's edit history in a day, whatever the posts say.
9. Public GPU pages of cloud companies and a university, and two lists of banned chip names (pages.py), plus ordinary names with too much memory (memory.py). 10. The Entity List, new rules on it, and Justice Department releases about chips (official.py).
Mondays it emails even if nothing was found. State: data/post_watch/ (gitignored), or reports/post_watch/ on GitHub. Each part that fails is
named in the email and retried from the same starting point the next day.
"""
import collections
import concurrent.futures as cf
import csv
import datetime as dt
import difflib
import gzip
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import archive
import arxiv
import chipnames
import evidence
import find_papers
import hourly
import memory
import official
import pages
import paper_watch
import public_issue
import public_rule
import tracker
from common import CLOUD, DATA, ENV, WATCH_DIR, gh

ROOT = arxiv.OUT.parent.parent
OUT = WATCH_DIR
FILE_REPOS = tracker.REPOS
HF_ORGS = """inclusionAI antgroup Qwen Alibaba-NLP Alibaba-DAMO-Academy alibaba-pai Tongyi-MAI Wan-AI tencent baidu deepseek-ai moonshotai
MiniMaxAI zai-org ByteDance ByteDance-Seed stepfun-ai openbmb internlm OpenGVLab BAAI XiaomiMiMo meituan-longcat Kwaipilot OpenMOSS-Team
sensenova Skywork m-a-p""".split()
COVER = re.compile(r"\b(?:" + "|".join(chipnames.WATCH) + r"|CF-NG-[A-Z0-9-]+)\b")
CHIP = re.compile(COVER.pattern + r"|\b(?:GB[23]00|B[23]00)\b")
REAL = chipnames.REAL
MANY_DELETED = 5
ADDED = []  # filled by files(), reported by added_names()


def web(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-script"}), timeout=90) as r:
        return r.read().decode("utf-8", "replace")


def net_removed(diff):
    """Names that a diff takes out more often than it puts in: {name: net count}."""
    n = collections.Counter()
    for line in diff.splitlines():
        if line[:1] in "+-" and line[:3] not in ("+++", "---"):
            for m in CHIP.finditer(line[1:].replace("_", " ")):
                n[m.group(0)] += 1 if line[0] == "-" else -1
    return {k: v for k, v in n.items() if v > 0}


def whole(diff):
    """What the weekly issue says about a commit beyond the lines it shows: every alternate name gone on balance, and how many files changed."""
    return {"gone": sorted(set(net_removed(diff)) & set(chipnames.WATCH)), "changed": len(re.findall(r"(?m)^diff --git ", diff))}


def commit_diff(repo, sha):
    p = subprocess.run(["gh", "api", f"repos/{repo}/commits/{sha}", "-H", "Accept: application/vnd.github.diff"], capture_output=True, env=ENV)
    return None if p.returncode else p.stdout.decode("utf-8", "replace")


def by_file(diff):
    """[(path, [removed lines that print an alternate name])]"""
    out = []
    for part in re.split(r"(?m)^diff --git ", diff)[1:]:
        path = re.match(r"a/(.+?) b/", part)[1]
        gone = [l[1:].strip() for l in part.splitlines() if l[:1] == "-" and l[:3] != "---" and COVER.search(l.replace("_", " "))]
        added = [l[1:].strip() for l in part.splitlines() if l[:1] == "+" and l[:3] != "+++"]
        for i, old in enumerate(gone):  # a line that was reworded, not deleted: show what it became
            new = difflib.get_close_matches(old, added, 1, 0.55)
            gone[i] = old + (f"\n    became: {new[0]}" if new else "")
        if gone and any(COVER.fullmatch(k) for k in net_removed(part)):
            out.append((path, gone))
    return out


PR_HISTORY = """query($o:String!,$n:String!,$k:Int!){repository(owner:$o,name:$n){pullRequest(number:$k){title body createdAt author{login} mergedBy{login}
  userContentEdits(first:50){nodes{editedAt editor{login} diff}}
  timelineItems(first:50,itemTypes:RENAMED_TITLE_EVENT){nodes{... on RenamedTitleEvent{previousTitle currentTitle createdAt}}}}}}"""


def pr_details(repo, number, finding):
    """Add who opened and merged a pull request, what it says about hardware, and how its title and text were changed."""
    owner, name = repo.split("/")
    pr = tracker.graphql(PR_HISTORY, [("o", owner), ("n", name), ("k", number)])["repository"]["pullRequest"]
    url = f"https://github.com/{repo}/pull/{number}"
    merger = (pr["mergedBy"] or {}).get("login")
    finding["facts"].append(f"Pull request {number}, opened {pr['createdAt'][:16].replace('T', ' ')} UTC: {url}")
    if pr["author"]:
        finding["facts"].append(evidence.account(pr["author"]["login"]))
    if merger:
        finding["facts"].append("Merged by: " + evidence.account(merger))
    for t in pr["timelineItems"]["nodes"]:
        finding["facts"].append(f"Renamed {t['createdAt'][:19].replace('T', ' ')} UTC, from \"{t['previousTitle']}\" to \"{t['currentTitle']}\"")
    said = [p.replace("\n", " ") for p in re.split(r"\n\s*\n", pr["body"] or "") if re.search(r"hardware|identifier|internal|sensitive|machine|" + CHIP.pattern, p)]
    if said:
        finding["quotes"].append(("What the pull request says about hardware", "\n\n".join(said)[:1800]))
    edits = sorted((e for e in pr["userContentEdits"]["nodes"] if e["diff"] is not None), key=lambda e: e["editedAt"])
    for a, b in list(zip(edits, edits[1:]))[:3]:
        cut = [l[1:] for l in difflib.unified_diff(a["diff"].splitlines(), b["diff"].splitlines(), lineterm="", n=0) if l[:1] == "-" and l[:3] != "---" and l[1:].strip()]
        if cut:
            finding["quotes"].append((f"Cut from the description {b['editedAt'][:16].replace('T', ' ')} UTC", "\n".join(cut)[:1200]))
            finding["edits"].append({"url": url, "editor": (b["editor"] or {}).get("login", "?"), "edited": b["editedAt"], "removed": []})
    finding["shots"].insert(0, (url, [pr["title"]], "The pull request"))
    finding["save"] += [(url, [pr["title"]]), (url + "/files", [])]
    finding["save"] += [(f"https://github.com/{who['login']}", [who["login"]]) for who in (pr["author"], pr["mergedBy"]) if who]
    commits, more, err = gh(f"repos/{repo}/pulls/{number}/commits?per_page=100")
    if err or more or len(commits) > 20:
        finding["facts"].append("Not every commit in this pull request was archived" + (f" ({err})" if err else f": the first 20 of {len(commits)}{'+' if more else ''} were"))
    # The .patch form is the one that shows each commit's email address and time zone.
    finding["save"] += [(f"https://github.com/{repo}/commit/{c['sha']}.patch", ["From: ", "Date: "]) for c in (commits or [])[:20]]


def commit_finding(repo, c, diff, gone):
    parent, subject = c["parents"][0]["sha"], c["commit"]["message"].splitlines()[0]
    who = (c.get("author") or {}).get("login")
    hit = by_file(diff)
    taken = sorted((k for k in gone if COVER.fullmatch(k)), key=lambda k: -gone[k])
    f = {"title": f"{', '.join(taken)} taken out of {len(hit)} file{'s' * (len(hit) != 1)} in {repo.split('/')[1]}", "url": c["html_url"], "quotes": [], "edits": [], "shots": [], "save": [(c["html_url"] + ".diff", sorted(k for k in gone if k in diff)), (c["html_url"], [])],
         "facts": [f"{c['commit']['committer']['date'][:16].replace('T', ' ')} UTC, commit message: \"{subject[:140]}\"",
                   "Names taken out: " + ", ".join(f"{k} x{v}{' (said to mean ' + chipnames.MAPPING[k] + ')' if k in chipnames.MAPPING else ''}" for k, v in gone.items())]}
    lines = []
    for path, cut in hit:
        last, _, err = gh(f"repos/{repo}/commits?path={urllib.parse.quote(path)}&sha={parent}&per_page=1")
        by = "" if err or not last else f"  (last changed by {(last[0].get('author') or {}).get('login') or last[0]['commit']['author']['name']}, {last[0]['commit']['committer']['date'][:10]})"
        lines.append(f"{path}{by}\n" + "\n".join("  - " + x[:450] for x in cut[:4]))
    f["quotes"].append((f"Lines removed that print an alternate name, in {len(hit)} file{'s' * (len(hit) != 1)}", "\n".join(lines)[:6000]))
    shown = {}
    for path, cut in hit:  # one screenshot per distinct set of names, so eight copies of one file give one picture
        shown.setdefault((Path(path).suffix, tuple(sorted({n for x in cut for n in COVER.findall(x.replace("_", " "))}))), (path, cut))
    for (_, names), (path, cut) in list(shown.items())[:5]:
        before = f"https://github.com/{repo}/blob/{parent}/{urllib.parse.quote(path)}?plain=1"
        text = gh_file(repo, path, parent)
        n = next((i for i, l in enumerate(text.splitlines(), 1) if names and names[0] in l), 1)
        f["shots"].append((f"{before}#L{n}", [names[0]], f"{path} just before the change"))
        f["save"].append((f"https://raw.githubusercontent.com/{repo}/{parent}/{urllib.parse.quote(path)}", [n for n in names if n in text]))
    number = re.search(r"\(#(\d+)\)", subject)
    if number:
        pr_details(repo, number[1], f)
    elif who:
        f["facts"].append(evidence.account(who))
    return f


def gh_file(repo, path, ref):
    p = subprocess.run(["gh", "api", f"repos/{repo}/contents/{urllib.parse.quote(path)}?ref={ref}", "-H", "Accept: application/vnd.github.raw"], capture_output=True, env=ENV)
    return "" if p.returncode else p.stdout.decode("utf-8", "replace")


def around(text, name, width=250):
    m = re.search(r"\b" + re.escape(name) + r"\b", text or "")
    return f"...{text[max(0, m.start() - width):m.end() + width]}..." if m else ""


def files(state, gaps):
    """Also keeps what public_issue.unchecked needs: repos not read this time, and commits that will never be read."""
    heads, today = state.setdefault("heads", {}), str(dt.datetime.now(dt.timezone.utc).date())
    unread, lost = [], [g for g in state.get("file_gaps", []) if g["day"] >= str(dt.date.today() - dt.timedelta(days=30))]
    state["files"], state["file_gaps"] = {"day": today, "unread": unread}, lost

    def never(text):
        gaps.append(text)
        lost.append({"day": today, "what": text})
    for repo in FILE_REPOS:
        new, path = [], f"repos/{repo}/commits?per_page=100"
        last = heads.get(repo)
        while path:
            page, path, err = gh(path)
            if err:
                gaps.append(f"{repo}: commits not checked ({err})")
                unread.append(gaps[-1])
                break
            shas = [c["sha"] for c in page]
            if not last:  # first run: start from here
                heads[repo] = shas[0]
                never(f"{repo}: read for the first time, so earlier commits were not checked")
                break
            new += page[:shas.index(last)] if last in shas else page
            if last in shas:
                break
            if len(new) >= 1000 or not path:
                never(f"{repo}: last commit seen is no longer in the history; only the newest {len(new)} checked")
                break
        if err or not new:
            continue
        with cf.ThreadPoolExecutor(5) as pool:
            diffs = list(pool.map(lambda c: commit_diff(repo, c["sha"]), new))
        for c, diff in zip(new, diffs):
            if diff is None:
                never(f"{repo} commit {c['sha'][:8]}: diff not readable (often too large)")
                continue
            keep_added(repo, c, diff)
            gone = net_removed(diff)
            if any(COVER.fullmatch(k) for k in gone):
                matches, dropped = public_rule.check_commit(diff)
                if matches:  # kept for public_preview.py
                    with open(OUT / "commits.jsonl", "a") as f:
                        f.write(json.dumps({"repo": repo, "sha": c["sha"], "date": c["commit"]["committer"]["date"], "subject": c["commit"]["message"].splitlines()[0],
                                            "matches": matches, "dropped": dropped, **whole(diff)}) + "\n")
                f = commit_finding(repo, c, diff, gone)
                if matches:  # shown crossed out instead
                    f["quotes"] = f["quotes"][1:]
                yield f | {"changes": matches[:3], "routine": not matches and not always_look(gone)}
        heads[repo] = new[0]["sha"]


def always_look(names):
    """Unexplained names, and the ones marked in chips.yaml, are always worth a look."""
    return bool(set(names) & chipnames.LOOK)


def keep_added(repo, c, diff):
    """If a commit put an alternate name into files, keep each file as it was then."""
    for part in re.split(r"(?m)^diff --git ", diff)[1:]:
        path = re.match(r"a/.+? b/(.+)", part)[1]
        plus = [l[1:] for l in part.splitlines() if l[:1] == "+" and l[:3] != "+++"]
        names = sorted({n for l in plus for n in COVER.findall(l.replace("_", " "))} - {n for l in part.splitlines() if l[:1] == "-" for n in COVER.findall(l.replace("_", " "))})
        if not names:
            continue
        text = gh_file(repo, path, c["sha"])
        if text:
            out = OUT / "added" / f"{repo.replace('/', '__')}__{c['sha'][:8]}__{path.replace('/', '__')[-120:]}"
            out.parent.mkdir(exist_ok=True)
            out.write_text(text[:1_000_000])
        ADDED.append({"title": f"{repo}: {path} now names {', '.join(names)}", "url": c["html_url"],
                      "routine": not always_look(names), "facts": [f"{c['commit']['committer']['date'][:16].replace('T', ' ')} UTC, {c['commit']['message'].splitlines()[0][:140]}"] + ([] if text else ["The file could not be copied"]),
                      "quotes": [("Lines added", "\n".join(l.strip()[:300] for l in plus if COVER.search(l.replace("_", " ")))[:1200])],
                      "save": [(f"https://raw.githubusercontent.com/{repo}/{c['sha']}/{urllib.parse.quote(path)}", names)]})


def added_names(state, gaps):
    yield from ADDED


def deleted_history(state, gaps):
    """Accounts that deleted old versions of many posts on one day. Rows are written by monitor.py."""
    done, by = set(state.get("deleted_seen", [])), collections.defaultdict(dict)
    for p in sorted((ROOT / "reports/history_deleted").glob("*.jsonl.gz"))[-7:]:
        for r in map(json.loads, gzip.open(p, "rt")):
            by[r["by"], r["last"][:10]][r["url"]] = r
    for (who, day), posts in sorted(by.items(), key=lambda kv: kv[0][1]):
        key = f"{who}|{day}"
        if len(posts) >= MANY_DELETED and key not in done and who not in monitor_bots():
            done.add(key)
            named = sum(r["names_chip"] for r in posts.values())
            yield {"title": f"{who} deleted old versions of {len(posts)} posts on {day}", "url": next(iter(posts)), "save": [], "routine": not named,
                   "facts": [f"{named} of them have a surviving version that names a watched chip", evidence.account(who)] + ([f"20 of {len(posts)} posts shown"] if len(posts) > 20 else []),
                   "quotes": [("Posts", "\n".join(f"{u} ({r['deleted']} of {r['versions']} versions deleted)" for u, r in list(posts.items())[:20]))]}
    state["deleted_seen"] = sorted(done, key=lambda k: k[-10:])[-200:]


def monitor_bots():
    import monitor
    return monitor.BOTS


def latest(ids):
    """{paper id: newest version number}, from arXiv's API, 50 papers a request."""
    out = {}
    for i in range(0, len(ids), 50):
        x = web("https://export.arxiv.org/api/query?max_results=50&id_list=" + ",".join(ids[i:i + 50]))
        out.update({m[1]: int(m[2]) for m in re.finditer(r"<id>https?://arxiv\.org/abs/([\d.]+)v(\d+)</id>", x)})
        time.sleep(4)
    return out


def versions(state, gaps):
    seen = state.setdefault("papers", {})
    with open(arxiv.OUT / "papers.csv") as f:
        ids = set(seen) | {r["id"] for r in csv.DictReader(f)} | set((arxiv.OUT / "watch.txt").read_text().split())
    if not seen:
        ids |= set(json.loads((DATA / "research/hunt/ax_candidates.json").read_text()))
    now = latest(sorted(ids))
    missing = ids - set(now)
    if missing:
        gaps.append(f"arXiv returned nothing for {len(missing)} of {len(ids)} papers: {' '.join(sorted(missing)[:5])}")
    for pid, v in sorted(now.items()):
        old = seen.get(pid, v)
        if v > old:
            (ta, block), (tb, _) = arxiv.paper_text(f"{pid}v{old}"), arxiv.paper_text(f"{pid}v{v}")
            if ta is None or tb is None:
                gaps.append(f"arXiv {pid}: v{old} or v{v} has no readable text (possibly withdrawn): https://arxiv.org/abs/{pid}")
            elif gone := sorted(set(CHIP.findall(ta)) - set(CHIP.findall(tb))):
                title, authors = arxiv.meta(pid)
                quotes = [(f"v{old}, around \"{n}\"", around(ta, n)) for n in gone]
                for n in gone:  # the same passage in the new version, found by the words just before the name
                    words = ta[:re.search(r"\b" + re.escape(n) + r"\b", ta).start()].split()[-9:-3]
                    at = tb.find(" ".join(words))
                    quotes.append((f"v{v}, same passage", f"...{tb[max(0, at - 150):at + 400]}..." if words and at >= 0 else "not found; the passage was rewritten or cut"))
                yield {"title": title, "url": f"https://arxiv.org/abs/{pid}", "quotes": quotes,
                       "facts": [f"{', '.join(gone)} was in v{old}, not in v{v}", f"Authors: {authors}", f"Author block as printed: {block[:400]}"],
                       "shots": [(f"https://arxiv.org/html/{pid}v{old}", [n], f"v{old}, with {n}") for n in gone[:3]],
                       "save": [(f"https://arxiv.org/html/{pid}v{old}", gone)] + [(f"https://arxiv.org/{k}/{pid}v{x}", ["%PDF"] if k == "pdf" else [pid]) for x in (old, v) for k in ("abs", "pdf")]}
        seen[pid] = v


def openalex(query, extra=""):
    p = {"filter": f"fulltext.search:{query},from_publication_date:{dt.date.today() - dt.timedelta(days=60)}{extra}", "per-page": 100,
         "cursor": "*", "api_key": find_papers.key(), "select": "id,doi,title,publication_date,locations"}
    while p["cursor"]:
        body = json.loads(web("https://api.openalex.org/works?" + urllib.parse.urlencode(p)))
        yield from ((pid, w["title"]) for w in body["results"] if (pid := find_papers.arxiv_id(w)))
        p["cursor"] = body["meta"].get("next_cursor") if body["results"] else None


def new_papers(state, gaps):
    first = "searched" not in state
    done, papers = set(state.get("searched", [])), state["papers"]
    cover = dict(openalex("(" + " OR ".join(f'"{n}"' for n in chipnames.WATCH) + ") AND (GPU OR NVIDIA)"))
    real = dict(openalex("(" + " OR ".join(REAL) + ") AND (GPU OR NVIDIA)", ",authorships.institutions.country_code:cn|hk"))
    todo = [p for p in cover if p not in done and p not in papers]
    fresh = [p for p in real if p not in papers]
    if first:  # the weekly GitHub run has already read the cover-name papers it found
        todo = []
    for pid in todo[:20]:
        text, block = arxiv.paper_text(pid)
        names, quote = arxiv.find(text or "")
        if names:
            meant = ", ".join(n + (f" (said to mean {chipnames.MAPPING[n]})" if n in chipnames.MAPPING else "") for n in names)
            yield {"title": cover[pid], "url": f"https://arxiv.org/abs/{pid}", "quotes": [(f"Around \"{n}\"", around(text, n)) for n in names],
                   "facts": [f"Prints {meant}", f"Authors: {arxiv.meta(pid)[1]}", f"Start of the paper as printed: {text[max(0, text.find('arXiv:' + pid)):][:500] if len(block) < 150 or '<div' in block else block[:400]}"],
                   "shots": [(f"https://arxiv.org/html/{pid}", [names[0]], f"The paper, with {names[0]}")],
                   "save": [(f"https://arxiv.org/html/{pid}", names), (f"https://arxiv.org/abs/{pid}", [pid]), (f"https://arxiv.org/pdf/{pid}", ["%PDF"])]}
        done.add(pid)
    if len(todo) > 20:
        gaps.append(f"new papers: 20 of {len(todo)} read today, the rest tomorrow")
    papers.update(latest(sorted(set(todo[:20]) | set(fresh))))
    state["searched"] = sorted(done | (set(cover) if first else set()))
    state["added"] = len(fresh)


def hf_changes(repo, since):
    commits = [c for c in json.loads(web(f"https://huggingface.co/api/models/{repo}/commits/main"))]
    for new, old in zip(commits, commits[1:]):
        if new["date"][:19] <= since:
            break
        text = []
        for c in (old, new):
            try:
                text.append(web(f"https://huggingface.co/{repo}/raw/{c['id']}/README.md"))
            except urllib.error.HTTPError as err:
                if err.code != 404:
                    raise
                text.append("")
        gone = set(CHIP.findall(text[0])) - set(CHIP.findall(text[1]))
        if gone and text[1]:
            at = f"https://huggingface.co/{repo}/commit/{new['id']}"
            old_page = f"https://huggingface.co/{repo}/blob/{old['id']}/README.md"
            yield {"title": f"{repo}: {', '.join(sorted(gone))} removed", "url": at, "save": [(old_page.replace("/blob/", "/raw/"), sorted(gone)), (at, [])],
                   "facts": [f"{new['date'][:16].replace('T', ' ')} UTC, by {', '.join(a.get('user', '?') for a in new.get('authors', []))}: {new['title']}"],
                   "quotes": [(f"Before, around \"{n}\"", around(text[0], n)) for n in sorted(gone)],
                   "shots": [(at, [sorted(gone)[0]], "The change on Hugging Face")]}


def hugging_face(state, gaps):
    since, started = state.get("hf"), dt.datetime.now(dt.timezone.utc).isoformat()[:19]
    if since:
        repos = []
        for org in HF_ORGS:
            page = json.loads(web(f"https://huggingface.co/api/models?author={org}&sort=lastModified&direction=-1&limit=100&full=true"))
            hit = [m["id"] for m in page if m["lastModified"][:19] > since]
            repos += hit
            if len(hit) == 100:
                gaps.append(f"Hugging Face {org}: only the 100 newest changed models checked")
        def check(repo):
            try:
                return list(hf_changes(repo, since))
            except urllib.error.HTTPError as err:
                if err.code not in (401, 403, 404):  # those mean locked or removed; anything else fails the whole part
                    raise
                gaps.append(f"Hugging Face {repo}: page is locked or gone ({err.code})")
                return []
        with cf.ThreadPoolExecutor(4) as pool:
            for found in pool.map(check, repos):
                yield from found
    state["hf"] = started


def offline(state, gaps):
    repos = (ROOT / "repos.txt").read_text().split()
    with cf.ThreadPoolExecutor(8) as pool:
        err = dict(zip(repos, pool.map(lambda r: gh(f"repos/{r}")[2], repos)))
    gone, old = sorted(r for r in repos if err[r] == "404"), state.get("gone")
    odd = [r for r in repos if err[r] not in (None, "404")]
    if odd:
        gaps.append(f"could not check whether these are online: {', '.join(odd[:5])}")
    if old is not None:
        for r in gone:
            if r not in old:
                url = f"https://github.com/{r}"
                copy = json.loads(web("https://archive.org/wayback/available?url=" + url))["archived_snapshots"].get("closest", {}).get("url")
                yield {"title": f"{r} went offline", "url": url, "facts": [f"Newest archived copy: {copy}" if copy else "No archived copy found"],
                       "shots": [(url, ["404"], "The page now")], "save": []}
        yield from ({"title": f"{r} is back online", "url": f"https://github.com/{r}", "facts": [], "save": [f"https://github.com/{r}"], "routine": True}
                    for r in old if r not in gone and r not in odd)
    state["gone"] = sorted(set(gone) | (set(old or []) & set(odd)))


def single_edits(state, gaps):
    if CLOUD:  # written by monitor.py, once a day
        rows = [json.loads(x) for p in sorted((ROOT / "reports/removals").glob("*.jsonl.gz"))[-10:] for x in gzip.open(p, "rt")]
    else:
        rows = [json.loads(x) for x in (hourly.OUT / "removals.jsonl").read_text().splitlines()]
    since = str(dt.date.today() - dt.timedelta(days=10))
    rows = [r for r in rows if r["edited"] >= since]
    key = lambda r: f"{r['url']}|{r['edited']}"
    old = set(state.get("edits_seen", map(key, rows)))
    for who, posts in hourly.name_removers([r for r in rows if key(r) not in old], swaps=True).items():
        for url, es in posts.items():
            gone = {n for e in es for n in e["removed"] if COVER.fullmatch(n) or e.get("history")}
            if gone:
                changes = [m for e in es for m in (public_rule.check(e["before"], e["after"])[0] or []) if not e.get("history")]
                cut = [l for e in es for l in difflib.unified_diff((e["before"] or "").splitlines(), (e["after"] or "").splitlines(), lineterm="", n=0)
                       if l[:1] == "-" and l[:3] != "---" and COVER.search(l)]
                yield {"title": f"{who} took {', '.join(sorted(gone))} out of {public_issue.short(url)}", "url": url, "save": [url],
                       "changes": changes[:3], "routine": not changes and not any(e.get("history") for e in es) and not always_look(gone),
                       "facts": [f"Edited {es[0]['edited'][:16].replace('T', ' ')} UTC",
                                 evidence.account(who)] + [f"{e['history']['deleted']} of {e['history']['versions']} versions were deleted from the edit history by {who}, last at {e['edited'][:16].replace('T', ' ')} UTC"
                                                           for e in es if e.get("history")],
                       "quotes": [] if changes else [("Lines removed or rewritten", "\n".join(l[1:501] for l in cut[:6]))],
                       "edits": [{"url": url, "editor": who, "edited": e["edited"], "removed": e["removed"]} for e in es[:2] if not e.get("history")]}
    state["edits_seen"] = sorted({k for k in old if k.rsplit("|", 1)[1] >= since} | set(map(key, rows)))
    state.pop("edits", None)


def wrong_memory(state, gaps):
    """Issues memory.py found since the last run. The first run only sets the starting point."""
    rows, old = memory.load(), state.get("memory")
    for url in sorted({r["url"] for r in rows if not r["first"]} - set(old or [])) if old is not None else []:
        r = next(r for r in rows if r["url"] == url)
        yield {"title": f"A GPU shown as {r['name']} has {r['mib']:,} MiB of memory; that model has at most {memory.MOST[r['name']]:,}", "url": url, "facts": [f"Posted {r['created']}"],
               "routine": False, "save": [(url, [r["name"]])], "shots": [(url, [r["name"]], "The post now")], "quotes": [("What it shows", r["line"])]}
    state["memory"] = sorted({r["url"] for r in rows})


D = public_issue.T["daily"]
PARTS = [("Alternate names removed from files in code repos", files), ("Papers that dropped a chip name in a new version", versions),
         ("New papers printing an alternate name", new_papers), ("Hugging Face model pages that dropped a chip name", hugging_face),
         ("Watched repos that went offline or came back", offline), ("Edits to GitHub posts that removed an alternate name", single_edits),
         ("Files that started naming an alternate name", added_names), ("Accounts that deleted edit history on many posts", deleted_history),
         ("Ordinary chip names with too much memory", wrong_memory),
         ("Public pages about GPUs that changed", lambda state, gaps: pages.check(gaps)), ("Entity List, export rules and Justice Department cases", official.check)]


NOTE = re.compile(r"Wayback copies are not confirmed|\d+ of \d+ (?:shown|screenshots taken)")


def split_gaps(gaps):
    """(what could not be checked, smaller notes)"""
    return [g for g in gaps if not NOTE.search(g)], [g for g in gaps if NOTE.search(g)]


def summary(worth, routine, gaps):
    counts = [(len(worth), "n_worth"), (len(routine), "n_routine"), (len(split_gaps(gaps)[0]), "n_missed")]
    said = [D[k].format(n=n) for n, k in counts if n]
    return (", ".join(said) + "." if said else D["nothing"]) if worth or routine else " ".join([D["nothing"], *(x + "." for x in said)])


def subject_line(worth, routine, gaps, lost):
    if worth:
        return D["subject_worth"].format(title=worth[0]["title"]) + (D["subject_more"].format(n=len(worth) - 1) if len(worth) > 1 else "")
    if any(g.startswith("NOT CHECKED") for g in gaps):
        return D["subject_failed"]
    return D["subject_routine"].format(n=len(routine)) if routine else D["subject_lost"] if lost else D["subject_nothing"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    trying = "--no-send" in sys.argv
    path, today = OUT / "state.json", dt.datetime.now(dt.timezone.utc).date()
    state = json.loads(path.read_text()) if path.exists() else {}
    if state.get("day") == str(today) and "--force" not in sys.argv:
        queue = archive.run(600, rounds=1)  # the hourly runs in between finish what the Wayback Machine did not take
        print("already ran", today, "| archive copies still open:", len(archive.waiting(queue)))
        return
    first, gaps, sections, total = not state, [], [], 0
    for title, part in PARTS:
        trial = json.loads(json.dumps(state))  # a part that fails keeps its old starting point
        try:
            found = list(part(trial, gaps))
            state = trial
        except (Exception, SystemExit) as err:
            gaps.append(f"NOT CHECKED: {title} ({type(err).__name__}: {str(err)[:100]})")
            continue
        print(title, len(found), flush=True)
        total += len(found)
        if found:
            if len(found) > 30:
                gaps.append(f"{title}: 30 of {len(found)} shown")
            sections.append((title, found[:30]))
    if "--replay" in sys.argv:
        repo, sha = sys.argv[sys.argv.index("--replay") + 1].split("@")
        c, diff = gh(f"repos/{repo}/commits/{sha}")[0], commit_diff(repo, sha)
        sections.append(("Test: a change already reported", [commit_finding(repo, c, diff, net_removed(diff))]))
        total += 1
    queue = archive.load()
    lost, late = archive.gave_up(queue), archive.finished_late(queue)
    gaps += [f"NOT ARCHIVED after {r['tries']} tries: {u} ({archive.describe(r).split(';')[0]}; from \"{r['title']}\")" for u, r in lost.items()]
    failed = any(g.startswith("NOT ") for g in gaps)
    if today.weekday() == 0 or total or failed:
        worth, routine = ([dict(f, part=t) for t, fs in sections for f in fs if bool(f.get("routine")) == r] for r in (False, True))
        for f in routine:  # no pictures of these; the pages are still archived
            f["shots"], f["edits"] = [], []
        checked = D["checked"].format(papers=len(state.get("papers", {})), repos=len(FILE_REPOS), orgs=len(HF_ORGS), online=len((ROOT / "repos.txt").read_text().split()))
        finished, late = list(late), [r["copy"] for r in late.values()]
        head = summary(worth, routine, gaps)
        subject = subject_line(worth, routine, gaps, lost)
        if "--dry-run" in sys.argv:
            print(subject, evidence.markdown(head, worth, routine, *split_gaps(gaps), checked, late), sep="\n\n")
        elif not first:
            if "--extra" in sys.argv:  # hand-written findings, as a JSON list
                worth += [dict(f, part="Background, checked by hand") for f in json.loads(Path(sys.argv[sys.argv.index("--extra") + 1]).read_text())]
            if worth or routine:
                evidence.collect(worth + routine, OUT / "shots" / f"{dt.datetime.now():%Y-%m-%d-%H%M}", gaps)
            head = summary(worth, routine, gaps)  # taking the screenshots can add gaps
            missed, notes = split_gaps(gaps)
            groups = [(D["worth"], worth), (D["routine"], routine)]
            groups = [(t, fs) for t, fs in groups if fs]
            tail = [f"{D['missed']}:", *(f"- {g}" for g in missed), ""] if missed else []
            tail += [checked, *notes, *late]
            plain = "\n".join([head, ""] + [f"{t}\n" + "\n".join(f"- {f['title']}\n  {f['url']}" for f in fs) + "\n" for t, fs in groups] + tail)
            note = Path(sys.argv[sys.argv.index("--note") + 1]).read_text() if "--note" in sys.argv else f"<p>{head}</p>"
            if "--subject" in sys.argv:
                subject = sys.argv[sys.argv.index("--subject") + 1]
            try:
                if CLOUD:
                    evidence.shrink(worth + routine)
                    edition = f"{'test-' if trying else ''}{dt.datetime.now(dt.timezone.utc):%Y-%m-%d}"
                    evidence.buttondown(("[Test] " if trying else "") + subject, evidence.markdown(head, worth, routine, missed, notes, checked, late), edition)
                else:
                    evidence.send(subject, groups, note, plain, "\n".join(tail), deliver=not trying)
            except Exception as err:  # never lose the alert: queue the plain version
                if CLOUD or trying:  # nothing is saved, so the next run finds and sends it again
                    raise
                print("rich email failed:", type(err).__name__, err)
                hourly.mailme(subject, plain)
            queue = archive.load()
            for u in lost:
                queue[u]["reported"] = True
            for u in finished:
                queue[u]["told_unfinished"] = False
            for u in {u for f in worth + routine for u, r in f.get("saved", []) if r["status"] != "ok"}:
                queue[u]["told_unfinished"] = True
            archive.store(queue)
    if "--dry-run" not in sys.argv and not trying:
        state["day"] = str(today)
        path.write_text(json.dumps(state, indent=1))
    print("gaps", len(gaps), *gaps[:10], sep="\n  ")


if __name__ == "__main__":
    main()
