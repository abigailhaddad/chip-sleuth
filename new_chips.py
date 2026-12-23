"""Catch NVIDIA chips we don't know about yet.

Three checks:
 1. Lists: NVIDIA's driver README (table of every supported GPU + device ID) and the
    public PCI ID database. Any added, removed or renamed NVIDIA entry is logged.
 2. Hardware vs name: in a GPU dump, a Blackwell device ID next to a GPU name that
    isn't a Blackwell name.
 3. Unknown names: GPU names in newly opened GitHub issues (collect_env / nvidia-smi
    output) whose model number is on neither list, plus known alternate names and
    "NVIDIA Graphics Device" (what the driver prints when it has no name for a chip).

Issue search matches bodies and comments; comments are fetched (first 100) when the body has no GPU text. and at most 1000 results per query;
ranges over that are split. It is a daily feed, not an enumeration of GitHub.

Usage: python3 new_chips.py [--quiet] [--day YYYY-MM-DD]
Output: data/new_chips/ (lists/, known.json, changes.jsonl, flags.jsonl, seen.txt, gaps.txt)
"""
import collections
import datetime as dt
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote

from chipnames import MAPPING, WATCH as ALIASES
from common import DATA, gh

OUT = DATA / "new_chips"
README = "repos/NVIDIA/open-gpu-kernel-modules"
PCI_URL = "https://pci-ids.ucw.cz/v2.2/pci.ids"
QUERIES = ['"GPU 0: NVIDIA"', '"NVIDIA-SMI"', '"GPU models and configuration"',
           '"Compute Capability: 10.0"', '"Compute Capability: 10.3"', '"Compute Capability: 12.0"']
BROAD = "NVIDIA"  # ~8,500 new issues a day; bodies only, comment-only hits are counted, not read


def model_token(name):
    """First word with a digit: 'NVIDIA B300 SXM6 AC' -> B300, 'GeForce RTX 4090 D' -> 4090."""
    name = re.sub(r"^NVIDIA\s+", "", name.strip(), flags=re.I)
    name = re.sub(r"\b(RTX|GTX|MX)(\d{3,4})", r"\1 \2", name, flags=re.I)  # "RTX5090" -> "RTX 5090"
    for w in re.split(r"[\s/\-_,()\[\]]+", name):
        if re.search(r"\d", w) and re.match(r"^[A-Za-z]{0,4}\d{1,4}[A-Za-z]{0,3}$", w):
            return w.upper()
    return None


def fetch_lists():
    """{source: {key: name}} plus the README commit sha."""
    commits, _, err = gh(f"{README}/commits?path=README.md&per_page=1")
    if err:
        raise RuntimeError(f"driver README commits: {err}")
    sha = commits[0]["sha"]
    p = subprocess.run(["gh", "api", f"{README}/contents/README.md?ref={sha}",
                        "-H", "Accept: application/vnd.github.raw"], capture_output=True, text=True)
    drv_text = p.stdout
    drv = {}
    for m in re.finditer(r"^\|\s*(NVIDIA[^|]*?)\s*\|\s*([0-9A-F]{4})((?:\s+[0-9A-F]{4}){0,2})\s*\|", drv_text, re.M):
        drv[(m.group(2) + m.group(3)).replace(" ", ":").strip(":") or m.group(2)] = m.group(1)
    req = urllib.request.Request(PCI_URL, headers={"User-Agent": "pci-ids-diff"})
    pci_text = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    pci, inside, dev = {}, False, None
    for line in pci_text.splitlines():
        if re.match(r"^[0-9a-f]{4} ", line):
            inside = line.startswith("10de ")
            continue
        if not inside or line.startswith("#"):
            continue
        if m := re.match(r"^\t([0-9a-f]{4})  (.+)$", line):
            dev = m.group(1)
            pci[dev] = m.group(2)
        elif (m := re.match(r"^\t\t([0-9a-f]{4}) ([0-9a-f]{4})  (.+)$", line)) and dev:
            pci[f"{dev}:{m.group(1)}:{m.group(2)}"] = m.group(3)
    if len(drv) < 300 or len(pci) < 1000:  # guard against a bad fetch looking like mass removals
        raise RuntimeError(f"list too short: driver {len(drv)}, pci {len(pci)}")
    return {"driver_readme": drv, "pci_ids": pci}, sha, drv_text, pci_text


def known_tokens(lists):
    toks, blackwell_ids = set(), set()
    for src, d in lists.items():
        for key, name in d.items():
            for part in [name] + re.findall(r"\[([^\]]+)\]", name):
                for piece in part.split("/"):
                    if t := model_token(piece):
                        toks.add(t)
            # Blackwell device IDs: PCI chip codes GB1xx/GB2xx (B200, B300, RTX 50, RTX PRO)
            if src == "pci_ids" and ":" not in key and re.match(r"GB\d", name):
                blackwell_ids.add(key.upper())
    return toks | {a.upper() for a in ALIASES}, blackwell_ids


def diff_lists(old, new):
    rows = []
    for src in new:
        a, b = old.get(src, {}), new[src]
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                rows.append({"source": src, "key": k, "was": a.get(k), "now": b.get(k)})
    return rows


NAME_RES = [
    re.compile(r"GPU [\d,]+: (NVIDIA [^\n\r(\\'\"`|]+?)\s*(?:\(UUID|\n|\r|\\|$)"),
    re.compile(r"\|\s+\d+\s+(NVIDIA [A-Za-z0-9 \-]+?)\s+(?:On|Off)\s+\|"),
    re.compile(r"Product Name\s*:\s*(NVIDIA [^\n\r]+)"),
]
# Prose and tables: "measured on an NVIDIA L20D", "| NVIDIA L20X |", "8x NVIDIA B300 / L20D"
FREE = re.compile(r"\bNVIDIA\s+(?:GeForce\s+|Tesla\s+|Quadro\s+|RTX\s+PRO\s+|Jetson\s+|DGX\s+|HGX\s+)?([A-Z]{1,3}\d{1,4}[A-Za-z]{0,3})\b")
# Tokens after "NVIDIA" that are not GPU models: architectures, driver branches, formats, buses, switches
NOT_CHIPS = re.compile(r"^(SM\d+[AX]?|AV1|BF16|D3D\d*|FY\d+|GR00T|R\d{3}|FP\d+|ARM\d*|DX\d+|I2C|BAR\d|SN\d{4}|Q\d|X86|X64|CUDA\d*|PCIE\d*|G?DDR\d|HBM\d\w*|NV\d+|CC\d+)$")
# Facts only a Blackwell chip or an H200 has: shader model 100/103, compute capability 10.0/10.3, 148 or 132 SMs, their memory sizes
SPECS = re.compile(r"\bSM_?10[03]a?\b|\bCC ?10\.[03]\b|compute.?capability\W{1,4}10[., ]{1,2}[03]\b|\b1(?:48|32) SMs?\b|\b1(?:83359|43771) ?MiB", re.I)
DEVID = re.compile(r"Device Id\s*:\s*0x([0-9A-F]{4})10DE|\b10de:([0-9a-f]{4})\b", re.I)


def scan_body(body, toks, bw_ids, bw_toks):
    names = {m.group(1).strip() for r in NAME_RES for m in r.finditer(body)}
    for m in FREE.finditer(body):
        t = m.group(1)
        if t.endswith("s") and t[:-1].upper() in toks:  # "H100s"
            t = t[:-1]
        names.add("NVIDIA " + t)
    flags = []
    for n in sorted(names):
        t = model_token(n)
        if "GRAPHICS DEVICE" in n.upper():
            flags.append(("graphics_device", n))
        elif t and t in {a.upper() for a in ALIASES}:
            flags.append(("alternate_name", n))
        elif t and t not in toks and not NOT_CHIPS.match(t):
            flags.append(("unknown_model", n))
    for line in body.split("\n"):
        if SPECS.search(line):
            for m in FREE.finditer(line):
                t = m.group(1).upper()
                if t not in toks and not NOT_CHIPS.match(t) and t.rstrip("S") not in toks:
                    flags.append(("unknown_beside_specs", f"NVIDIA {m.group(1)}: {line.strip()[:160]}"))
    ids = {(m.group(1) or m.group(2)).upper() for m in DEVID.finditer(body)}
    real = {n for n in names if not NOT_CHIPS.match(model_token(n) or "")}
    if ids & bw_ids and real and not any(model_token(n) in bw_toks for n in real):
        flags.append(("blackwell_id_other_name", f"{sorted(ids & bw_ids)} with {sorted(names)}"))
    # sglang-style dumps print "GPU 0 Compute Capability: 10.0"; 10.x/11.x/12.x = Blackwell family
    gpu_names = {m.group(1): m.group(2).strip() for m in re.finditer(r"GPU (\d+): (NVIDIA [^\n\r(\\'\"`|]+?)\s*(?:\(|\n|\r|\\|$)", body)}
    for m in re.finditer(r"GPU (\d+) Compute Capability: (\d+)\.(\d+)", body):
        n = gpu_names.get(m.group(1))
        major = int(m.group(2))
        if n and major in (10, 11, 12) and model_token(n) not in bw_toks:
            flags.append(("blackwell_cc_other_name", f"{n} reports compute capability {major}.{m.group(3)}"))
        if n and major < 10 and re.match(r"^G?B\d", model_token(n) or ""):
            flags.append(("blackwell_name_old_cc", f"{n} reports compute capability {major}.{m.group(3)}"))
    # collect_env lines whose GPU name does not start with "NVIDIA" (e.g. "GPU 0,1: CF-NG-BZZ2-O")
    for m in re.finditer(r"GPU [\d,]+: (?!NVIDIA)([A-Za-z][^\n\r(\\]{1,40}?)\s*(?:\(|\n|\r|\\|$)", body):
        n = m.group(1).strip()
        if re.search(r"(?i)\bNVIDIA\b", n) or n[0].islower():  # board-maker prefix ("PNY NVIDIA GeForce ...") or log text ("out of memory")
            continue
        if not re.match(r"(?i)(AMD|Intel|Ascend|Huawei|Apple|Radeon|Instinct|MI\d|Tesla|Quadro|GeForce|RTX|PNY|MSI|ASUS|Gigabyte|Zotac|EVGA|Palit|Gainward|Inno3D|Colorful|Galax|KFA2|Leadtek|Manli|Maxsun|PowerColor|Sapphire|XFX)\b", n):
            flags.append(("non_nvidia_prefixed_name", n))
    # Known alternate name: L20's PCI ID (26BA) on hardware with Blackwell compute capability or a Blackwell ext device ID
    if re.search(r"(?i)\b(0x)?26ba(10de)?\b|649728222", body) and re.search(
            r"(?i)compute.?cap\w*\W+1[0-2]\.\d|\bsm_?1[02][03]a?\b|\bcc 1[0-2]\.\d|ext_device_id\W+(0x)?(29|31)[0-9a-f]{2}|12674", body):
        flags.append(("l20_pci_id_blackwell_cc", "PCI 26BA (L20) with Blackwell compute capability / ext device id"))
    return flags, names


def search(q, start, end, gaps, depth=0):
    """Issues created in [start, end); split the range when it has over 1000 hits."""
    full = f"{q} created:{start:%Y-%m-%dT%H:%M:%SZ}..{end - dt.timedelta(seconds=1):%Y-%m-%dT%H:%M:%SZ}"
    path = f"search/issues?q={quote(full)}&per_page=100"
    items, total = [], 0
    while path:
        data, path, err = gh(path)
        time.sleep(2.5)  # search API: 30 requests a minute
        if err:
            gaps.append(f"{full}: {err}")
            return items
        total = data["total_count"]
        if total > 1000 and depth < 6:
            mid = start + (end - start) / 2
            return search(q, start, mid, gaps, depth + 1) + search(q, mid, end, gaps, depth + 1)
        items += data["items"]
    if total > len(items):
        gaps.append(f"{full}: got {len(items)} of {total}")
    return items


KINDS = {
    "unknown_beside_specs": "Name on no public list, in the same line as specs only a Blackwell chip or an H200 has",
    "unknown_model": "Model number not on NVIDIA's driver list or the public PCI ID list (often a typo, or not a GPU at all)",
    "alternate_name": "A name on your list of alternate chip names",
    "graphics_device": "\"NVIDIA Graphics Device\": the driver had no name for the chip",
    "blackwell_id_other_name": "The hardware ID is a Blackwell chip but the name isn't",
    "blackwell_cc_other_name": "The compute capability is Blackwell-level but the name isn't",
    "blackwell_name_old_cc": "Blackwell-style name on hardware reporting an older compute capability",
    "non_nvidia_prefixed_name": "GPU name that doesn't start with NVIDIA (often a board maker or stray text)",
    "l20_pci_id_blackwell_cc": "Reports itself as an L20 but has Blackwell features (a known pattern)",
}


def claim(row):
    """' (said to mean B300)' for an alternate name, '' otherwise."""
    t = model_token(row["what"])
    return f" (said to mean {MAPPING[t]})" if row["kind"] == "alternate_name" and t in MAPPING else ""


SOURCES = {"driver_readme": "NVIDIA driver list", "pci_ids": "public PCI ID list"}


# Often typos or stray text: these wait for a weekly roundup instead of an email of their own.
WEEKLY_KINDS = {"unknown_model", "non_nvidia_prefixed_name"}


def roundup(rows, day, scanned, not_read, gaps, today):
    """Add rows to the weekly pile. Returns (subject, body) once a week has passed and there is something to send."""
    path = OUT / "roundup.json"
    pile = json.loads(path.read_text()) if path.exists() else {"since": str(today), "rows": [], "days": [], "scanned": 0, "not_read": 0, "gaps": 0}
    if scanned and str(day) not in pile["days"]:
        pile["rows"] += rows
        pile["days"].append(str(day))
        for k, v in (("scanned", scanned), ("not_read", not_read), ("gaps", gaps)):
            pile[k] += v
        path.write_text(json.dumps(pile))
    if (today - dt.date.fromisoformat(pile["since"])).days < 7 or not pile["rows"]:
        return None
    days = sorted(pile["days"])
    span = f"{days[0]} to {days[-1]}, {len(days)} day{'s' * (len(days) != 1)} checked,"
    _, body = email_text([], pile["rows"], span, pile["scanned"], pile["not_read"], pile["gaps"])
    return f"Chip sleuth weekly roundup: {len(pile['rows'])} unfamiliar GPU names", (
        "This is the weekly list of names that are most often typos. Stronger signs are emailed when they are found.\n\n" + body)


def send_mail(subject, body):
    subprocess.run(["/usr/bin/python3", str(Path.home() / "tools/mailme/mailme.py"), "--job", "chips", "--subject", subject],
                   input=body, text=True, check=True)


def email_text(changes, new_rows, day, scanned=0, not_read=0, gaps=0):
    """(subject, body) explaining list changes and first-seen names; new_rows are flags.jsonl rows."""
    subject = []
    lines = ["chip-sleuth looks for NVIDIA chips showing up under unfamiliar names. Each line is an automatic text match that",
             "nobody has checked. Open the link before relying on it.", ""]
    if new_rows:
        subject.append(f"{len(new_rows)} GPU name{'s' * (len(new_rows) != 1)} not seen before")
        lines += [f"GPU NAMES NOT SEEN BEFORE ({len(new_rows)})", "",
                  f"First time this check has seen them (it began with issues from 2026-12-15). Found in GitHub issues and pull requests opened on {day} (UTC).", ""]
        for kind in sorted({r["kind"] for r in new_rows}, key=lambda k: k in ("unknown_model", "non_nvidia_prefixed_name")):
            group = [r for r in new_rows if r["kind"] == kind]
            lines.append(f"{KINDS.get(kind, kind)}: {len(group)}")
            lines += [f"- {r['what'][:200]}{claim(r)}  {r['url']}" for r in group[:25]]
            if len(group) > 25:
                lines.append(f"(25 of {len(group)} shown; all are in {OUT / 'flags.jsonl'})")
            lines.append("")
        if any(claim(r) for r in new_rows):
            lines += ["What a name \"is said to mean\" comes from one blog post, not from anything this project has shown:",
                      "https://promontorylabs.com/blog/chips-1/", ""]
        lines += [f"Coverage: {scanned:,} issues and pull requests came up in the search; {not_read:,} of those were not read because the match",
                  f"was only in a title or comment. {gaps} search{'es' * (gaps != 1)} came back incomplete. This is not all of GitHub.", ""]
    if changes:
        subject.append(f"{len(changes)} change{'s' * (len(changes) != 1)} to the public chip lists")
        lines += [f"CHANGES TO THE PUBLIC LISTS OF NVIDIA CHIPS ({len(changes)})", "",
                  "Compared with the previous hourly check. A new entry can be a new chip, or just a correction to an old one.", ""]
        for c in changes[:40]:
            what = f"added {c['now']}" if not c["was"] else f"removed {c['was']}" if not c["now"] else f"{c['was']} renamed to {c['now']}"
            lines.append(f"- {what} (device ID {c['key']}, {SOURCES.get(c['source'], c['source'])})")
        if len(changes) > 40:
            lines.append(f"(40 of {len(changes)} shown; all are in {OUT / 'changes.jsonl'})")
        lines.append("")
    return "Chip sleuth: " + ", ".join(subject), "\n".join(lines)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "lists").mkdir(exist_ok=True)
    quiet = "--quiet" in sys.argv
    alerts, gaps = [], []
    now = dt.datetime.now(dt.timezone.utc)

    # 1. lists
    lists, sha, drv_text, pci_text = fetch_lists()
    stamp = now.strftime("%Y-%m-%d")
    (OUT / "lists" / f"{stamp}-driver-README-{sha[:10]}.md").write_text(drv_text)
    (OUT / "lists" / f"{stamp}-pci.ids").write_text(pci_text)
    kpath = OUT / "known.json"
    if kpath.exists():
        old = json.loads(kpath.read_text())
        changes = diff_lists(old["lists"], lists)
        for c in changes:
            c.update(seen=now.isoformat(timespec="minutes"), readme_sha=sha)
        with open(OUT / "changes.jsonl", "a") as f:
            f.write("".join(json.dumps(c) + "\n" for c in changes))
        if changes:
            alerts.append(f"{len(changes)} NVIDIA list change(s), e.g. {changes[0]['now'] or changes[0]['was']}")
    else:
        changes = []
        print("first run: baseline saved, nothing to compare")
    kpath.write_text(json.dumps({"saved": now.isoformat(timespec="minutes"), "readme_sha": sha, "lists": lists}))

    # 2 + 3. GPU dumps in issues opened on the day (default: yesterday UTC, a complete day)
    day = dt.date.fromisoformat(sys.argv[sys.argv.index("--day") + 1]) if "--day" in sys.argv else now.date() - dt.timedelta(days=1)
    done_path = OUT / "days_done.txt"
    done = set(done_path.read_text().split()) if done_path.exists() else set()
    toks, bw_ids = known_tokens(lists)
    bw_toks = {model_token(n) for k, n in lists["pci_ids"].items() if ":" not in k and k.upper() in bw_ids
               for n in re.findall(r"\[([^\]]+)\]", n) + [n]} | {t for t in toks if re.match(r"^G?B\d{3}", t)}
    nflags, new_rows = 0, []
    if str(day) not in done:
        start = dt.datetime.combine(day, dt.time(), dt.timezone.utc)
        seen_path = OUT / "seen.txt"
        seen = set(seen_path.read_text().split()) if seen_path.exists() else set()
        rows, scanned = [], {}
        for q in QUERIES:
            for it in search(q, start, start + dt.timedelta(days=1), gaps):
                scanned[it["html_url"]] = it
        narrow = set(scanned)
        for it in search(BROAD, start, start + dt.timedelta(days=1), gaps):
            scanned.setdefault(it["html_url"], it)
        comment_only = 0
        first_seen_names, name_counts, with_names = [], collections.Counter(), 0
        for url, it in scanned.items():
            text = it.get("body") or ""
            if "NVIDIA" not in text.upper() and url not in narrow:
                comment_only += 1  # broad hit whose match is in a comment or title: not read
            if "NVIDIA" not in text and it.get("comments") and url in narrow:  # search also matches comments
                cpath = it["comments_url"].split("api.github.com/")[1] + "?per_page=100"
                cs, _, err = gh(cpath)
                if err:
                    gaps.append(f"{url} comments: {err}")
                else:
                    text += "\n".join(c.get("body") or "" for c in cs)
            found, names = scan_body(text, toks, bw_ids, bw_toks)
            name_counts.update(names)
            with_names += bool(names)
            for kind, what in found:
                rows.append({"kind": kind, "what": what, "url": url, "created": it["created_at"],
                             "repo": it["repository_url"].split("repos/")[1], "day": str(day)})
                key = f"{kind}|{model_token(what.split(':')[0]) or what}"
                if key not in seen:
                    seen.add(key)
                    first_seen_names.append(f"{kind}: {what}")
                    new_rows.append(rows[-1])
        with open(OUT / "flags.jsonl", "a") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))
        seen_path.write_text("\n".join(sorted(seen)) + "\n")
        with open(OUT / "scanned.jsonl", "a") as f:
            f.write(json.dumps({"day": str(day), "issues": len(scanned), "with_gpu_names": with_names, "broad_not_read": comment_only, "flags": len(rows), "gaps": gaps, "names": dict(name_counts.most_common())}) + "\n")
        if True:  # gaps are logged in scanned.jsonl; don't retry the day every hour
            done_path.write_text("\n".join(sorted(done | {str(day)})) + "\n")
        nflags = len(rows)
        if first_seen_names:
            alerts.append(f"new GPU names: {'; '.join(first_seen_names[:3])}")
        print(f"{day}: {len(scanned)} issues ({comment_only} broad hits not read), {nflags} flags, {len(first_seen_names)} first-seen, {len(gaps)} gaps")
    if gaps:
        (OUT / "gaps.txt").write_text("\n".join(gaps) + "\n")
    print(f"lists: driver {len(lists['driver_readme'])}, pci {len(lists['pci_ids'])}, changes {len(changes)}")
    if alerts and not quiet:
        strong = [r for r in new_rows if r["kind"] not in WEEKLY_KINDS]
        if strong or changes:
            send_mail(*email_text(changes, strong, day, len(scanned) if new_rows else 0, comment_only if new_rows else 0, len(gaps)))
    if not quiet:
        done_today = str(day) not in done  # the issue sweep ran in this run
        weekly = roundup([r for r in new_rows if r["kind"] in WEEKLY_KINDS], day, len(scanned) if done_today else 0,
                         comment_only if done_today else 0, len(gaps), now.date())
        if weekly:
            send_mail(*weekly)
            (OUT / "roundup.json").write_text(json.dumps({"since": str(now.date()), "rows": [], "days": [], "scanned": 0, "not_read": 0, "gaps": 0}))
    for a in alerts:
        print("ALERT", a)


if __name__ == "__main__":
    main()
