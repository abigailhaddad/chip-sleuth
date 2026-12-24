"""What surrounds an edit in the weekly issue: the reason a pull request gives, which similar files were kept, and machines named beside a chip."""
import collections
import concurrent.futures as cf
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

import archive
import chipnames
import evidence
import public_preview as found

MACHINES = yaml.safe_load((Path(__file__).resolve().parent / "machines.yaml").read_text())
REASON = re.compile(r"hardware identif|should not be (?:published|public|disclosed|exposed)|publishable|confidential|desensiti|saniti[sz]e|redact|anonymi[sz]e|internal (?:hardware|machine|device|cluster)", re.I)
MOST = 150  # folders opened to see which chips the kept files name


def sentences(text):
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    parts = re.split(r"\n\s*\n|\n(?=\s*[-*#] )|(?<=[.!?])\s+(?=[A-Z])", text)
    return [" ".join(re.sub(r"^\s*(?:[-*#]+ )", "", p).split()) for p in parts if p.strip()]


def reason(c):
    """(sentence, pull request number, address) where the pull request says why identifiers were taken out, or None."""
    pulls, _, err = evidence.gh(f"repos/{c['repo']}/commits/{c['sha']}/pulls")
    for p in [] if err else pulls:
        for s in sentences(p.get("body")):
            if REASON.search(s) and len(s) < 500:
                return s, p["number"], p["html_url"]
    return None


def kept(c):
    """(files like the deleted ones before, deleted, real chips named in the ones kept, their folder). None unless every deleted one named an alternate chip name."""
    gone = {d["path"] for d in c["dropped"]}
    if not gone or not all(set(d["name"]) & set(chipnames.WATCH) for d in c["dropped"]):
        return None
    folder = {str(Path(p).parent.parent) for p in gone}
    ends = {Path(p).suffix for p in gone}
    commit, _, err = evidence.gh(f"repos/{c['repo']}/commits/{c['sha']}")
    if err or len(folder) != 1 or len(ends) != 1 or "." in folder:
        return None

    def files(sha):
        tree, _, err = evidence.gh(f"repos/{c['repo']}/git/trees/{sha}?recursive=1")
        return None if err or tree["truncated"] else {x["path"] for x in tree["tree"] if x["path"].startswith(min(folder) + "/") and x["path"].endswith(min(ends))}
    before, after = files(commit["parents"][0]["sha"]), files(c["sha"])
    if not before or after is None or before - after != gone or len(before) < 3 * len(gone):
        return None
    one = {}
    for p in sorted(before & after):
        one.setdefault(str(Path(p).parent), p)

    def chips(p):
        d, _, err = evidence.gh(f"repos/{c['repo']}/contents/{urllib.parse.quote(p)}?ref={c['sha']}")
        import base64
        text = "" if err else base64.b64decode(d.get("content") or "").decode("utf-8", "replace")
        return {n for n in [*sum(chipnames.GENERATIONS.values(), []), *chipnames.WATCH] if re.search(rf"(?<![A-Za-z0-9]){n}(?![A-Za-z0-9])", text)}
    if len(one) > MOST:
        return None
    with cf.ThreadPoolExecutor(5) as pool:
        named = set().union(*pool.map(chips, one.values()))
    return None if named & set(chipnames.WATCH) else (len(before), len(gone), sorted(named), min(folder))


def archived(url, when, needle):
    """The last Wayback copy from before `when` that still shows `needle`, or None."""
    stamp = re.sub(r"\D", "", when)[:14]
    q = f"https://web.archive.org/cdx/search/cdx?url={urllib.parse.quote(url.split('#')[0], safe='/:')}&fl=timestamp&filter=statuscode:200&to={stamp}&limit=-3"
    try:
        with urllib.request.urlopen(urllib.request.Request(q, headers=archive.AGENT), timeout=40) as r:
            stamps = r.read().decode().split()
    except OSError:
        return None
    for ts in reversed(stamps):
        copy = f"https://web.archive.org/web/{ts}/{url}"
        if archive.check(copy, [needle]) == "ok":
            return copy
    return None


def domains(url, wanted):
    """(commits from a wanted address, all commits) in a pull request. Only the part after the @ is looked at."""
    m = re.match(r"https://github\.com/([^/]+/[^/]+)/pull/(\d+)$", url)
    rows, _, err = evidence.gh(f"repos/{m[1]}/pulls/{m[2]}/commits?per_page=100") if m else ([], None, "not a pull request")
    seen = [] if err else [(r["commit"]["author"].get("email") or "").split("@")[-1].lower() for r in rows]
    return {w: seen.count(w) for w in wanted if w in seen}, len(seen)


def machines(posts, files):
    """{platform: [(kind, item, the machine's name as written)]} for every post and commit in the issue that names a known platform."""
    full = {(r["url"], r["edited"]): r for r in found.load()}
    out = collections.defaultdict(list)
    for name, d in MACHINES.items():
        for p in posts:
            r = full.get((p["url"], p["when"]))
            if r and (m := re.search(d["match"], r["after"] or "")):
                out[name].append(("post", p, m[0]))
        for c in files:
            m = next((m for x in c["matches"] if (m := re.search(d["match"], x["before"]))), None)
            if m:
                out[name].append(("commit", c, m[0]))
    return out
