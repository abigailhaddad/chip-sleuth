"""Public code and docs that say what an alternate chip name is, such as "8 x NVIDIA B300 (device reports as L20D)".

Usage: python3 said.py          search GitHub, add new lines to reports/said_in_code/lines.jsonl and rewrite its README
       python3 said.py --page   only rewrite the README
"""
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import chipnames

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "reports/said_in_code"
LINES = FOLDER / "lines.jsonl"
PAGES = 10  # GitHub never returns more than 1,000 files for one search
OWN = "abigailhaddad/"
NAMES = [n for n in chipnames.MAPPING if re.fullmatch(r"[A-Z]\w+", n)]
# Articles and link lists about these chips repeat the claim; they are not code saying it.
NEWS = re.compile(r"https?://|baidu|百度|alibaba|阿里|tencent|promontory|tom.s hardware|\bbanned\b|export control|disguis|unmask|deleted", re.I)
NEWS_PATH = re.compile(r"news|daily|digest|radar|briefing|/posts?/|_posts|papers?/|\.(?:html?|jsonl?|svg|lua|vb|xml)$", re.I)
JOIN = set("""a an the is are was as in on of this that these which reported reports report reporting labeled labelled labels label shown shows showing named name names called
 detected device devices driver scheduler gpu gpus nvidia sxm target runtime by nvidia-smi may be it its hardware card cards mib gb i.e aka alias 设备报告名 设备名 设备 报告名 名称字段为 显示为""".split())


def pairs(line, name):
    """Does this line itself join the name to the chip, with only linking words or punctuation between them?"""
    chip = chipnames.MAPPING[name]
    for a, b in ((name, chip), (chip, name)):
        for m in re.finditer(rf"(?i)(?<![A-Za-z0-9]){a}(?![A-Za-z0-9]|-(?:class|like))((?:(?!{a}|{b}).){{1,60}})(?<![A-Za-z0-9]){b}(?![A-Za-z0-9]|-(?:class|like))", line):
            gap = m[1]
            words = re.findall(r"[^\W\d_][\w.-]*", gap.lower())
            if "|" in gap or '": "' in gap or re.fullmatch(r"[\s,'\"]*(?:nvidia)?[\s,'\"]*", gap, re.I) and "," in gap:
                continue  # a list of chips, not a statement
            if "/" in gap and not set(words) - {"nvidia"}:
                continue  # "L20X / H200" can mean either one
            if re.search(r"\d", re.sub(r"\d+ ?(?:MiB|GB)", "", gap)) or not all(w.strip(".-") in JOIN for w in words):
                continue
            return True
    return False


def denies(line, name):
    return "INCONCLUSIVE" not in line and bool(re.search(rf"(?i)\bnot\W{{1,4}}(?:a |an |the )?(?:true |real )?\W{{0,4}}{chipnames.MAPPING[name]}\b", line))


def search(name):
    """([(repo, path, address, line)], how many files GitHub says there are, how many were read)"""
    out, read, total, page = [], 0, 1, 1
    while read < total and page <= PAGES:
        if page > 1:
            time.sleep(6.5)
        lines, total, n = one_page(name, page)
        out, read, page = out + lines, read + n, page + 1
        if not n:
            break
    return out, total, read


def one_page(name, page):
    q = ["gh", "api", "-X", "GET", "search/code", "-f", f'q="{name}" "{chipnames.MAPPING[name]}"', "-f", "per_page=100", "-f", f"page={page}", "-H", "Accept: application/vnd.github.text-match+json"]
    for wait in (30, 60, 0):
        p = subprocess.run(q, capture_output=True, text=True)
        if p.returncode == 0:
            break
        time.sleep(wait)
    else:
        raise OSError(p.stderr.strip()[:120])
    d, out = json.loads(p.stdout), []
    for i in d["items"]:
        repo, path = i["repository"]["full_name"], i["path"]
        if repo.startswith(OWN) or NEWS_PATH.search(path) or re.search(r"(?i)news|daily|digest|radar", repo):
            continue
        for t in i.get("text_matches", []):
            for line in t["fragment"].split("\n"):
                line = " ".join(line.split())
                if len(line) < 600 and "unverified" not in line and not NEWS.search(line) and (pairs(line, name) or denies(line, name) and re.search(rf"(?i)\b{name}\b", line)):
                    out.append((repo, path, i["html_url"], line[:300]))
    return out, d["total_count"], len(d["items"])


def load():
    return [json.loads(x) for x in LINES.read_text().splitlines()] if LINES.exists() else []


def agree(name, rows=None):
    """Repositories whose code says this name is the chip, leaving out any that also say it is not."""
    rows = [r for r in (load() if rows is None else rows) if r["name"] == name]
    return sorted({r["repo"] for r in rows} - set(disagree(name, rows)))


def disagree(name, rows):
    return sorted({r["repo"] for r in rows if r["name"] == name and r["denies"]})


def page(rows):
    md = lambda s: re.sub(r"([\\`*_\[\]<>|#~])", r"\\\1", s)
    out = ["# Public code that says what an alternate chip name is",
           "Lines found by searching GitHub for the alternate name and the real chip name together. These are the authors' own statements and nobody has checked their hardware. Later copies of the same file in other repositories are listed too. "
           "GitHub returns at most 1,000 files per name, so there may be more. Articles and link lists are left out."]
    for n in sorted(NAMES, key=lambda n: -len(agree(n, rows))):
        some = [r for r in rows if r["name"] == n]
        if some:
            k = len(agree(n, rows))
            out.append(f"## {n}: {k} {'repository says' if k == 1 else 'repositories say'} {chipnames.MAPPING[n]}")
            for denied in (False, True):
                part = [r for r in some if r["denies"] == denied]
                if part and denied:
                    out.append(f"Saying it is not the {chipnames.MAPPING[n]}:")
                seen, lines = set(), []
                for r in sorted(part, key=lambda r: (r["seen"], r["repo"], r["path"])):
                    if (r["repo"], r["line"]) not in seen:
                        seen.add((r["repo"], r["line"]))
                        lines.append(f"- [{md(r['repo'])}]({r['url']}), {'on the first search, ' if r['first'] else 'found '}{r['seen']}: {md(r['line'])}")
                out.append("\n".join(lines))
    return "\n\n".join(x for x in out if x) + "\n"


def main():
    rows = load()
    first, have = not rows, {(r["name"], r["repo"], r["path"], r["line"]) for r in rows}
    failed = []
    for i, n in enumerate([] if "--page" in sys.argv else NAMES):
        time.sleep(6.5 if i else 0)  # GitHub allows 10 code searches a minute
        try:
            got, total, read = search(n)
        except OSError as err:
            failed.append(n)
            print(n, "NOT CHECKED", err, file=sys.stderr)
            continue
        new = [g for g in dict.fromkeys(got) if (n, g[0], g[1], g[3]) not in have]
        rows += [{"name": n, "repo": r, "path": p, "url": u, "line": l, "denies": denies(l, n), "seen": str(dt.date.today()), "first": first} for r, p, u, l in new]
        print(n, total, "files,", read, "read,", len(got), "lines say it,", len(new), "new", flush=True)
    FOLDER.mkdir(parents=True, exist_ok=True)
    LINES.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (FOLDER / "README.md").write_text(page(rows))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
