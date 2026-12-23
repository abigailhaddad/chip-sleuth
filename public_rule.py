"""The automatic rule for a public chip watch: did an edit take a chip name out and keep the rest of the sentence?

check(before, after) -> (matches, reason). A match is {"kind", "name", "before", "after"}: the same sentence, table row or code line
in the two versions. Everything here is text comparison. It cannot say why an edit was made. Three kinds:

"removed": the name was taken out of a sentence that otherwise stayed. All of 1-4 below hold.
"swapped": an alternate name was replaced by the chip chipnames.MAPPING says it stands for (L20D -> B300), and every other word of
  the sentence stayed. A swap to any other chip is a correction or a different test, and is refused.
"deleted": a whole sentence with an alternate name was deleted and the rest of the post was left alone: no new or reworded
  sentence, at most MAX_CUT sentences gone, at least MIN_LEFT times as many left. "after" is "". Never used for real names.

check_history(row): someone deleted old versions of the post from GitHub's edit history, and the post no longer names a chip that a
surviving version names. Real names count here too: it takes two deliberate steps and is rare (18 of 1,538 posts that lost a name).

check_commit(diff) applies "removed" and "swapped" to the files of a commit. Deleted lines or files do not count by themselves,
because ordinary cleanups delete them all the time; they are returned next to a commit that also passes on some line.

Rules for "removed":
1. A watched name (chipnames.WATCH, or B200/B300/GB200/GB300) in the old text is nowhere in the new text, in any
   capitalization or glued to other characters.
2. No watched name is in the new text that was not in the old one (that is a swap or a correction, not a removal).
3. In one sentence, everything except the name stayed word for word. The name was cut, or replaced only by VAGUE words.
   What may go with the name: a count, brackets, and the words in ATTACHED.
4. At least MIN_KEPT other words of that sentence stayed (one is enough if the name was replaced by a word in GENERIC, as in
   "8x NVIDIA B300" -> "8x NVIDIA GPU"). If the name was cut and not replaced, the sentence must also name no other GPU model:
   "B300/GB200 only" -> "B300 only" is a change of scope. Exception: an alternate name cut together with its brackets, as in
   "H200 allocation (runtime name `NVIDIA L20X`)" -> "H200 allocation".
"""
import collections
import difflib
import re

import chipnames

MIN_KEPT = 4
MAX_CUT, MIN_LEFT = 3, 3
REAL = chipnames.REAL
NAME = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(sorted(map(re.escape, chipnames.WATCH + REAL), key=len, reverse=True)) + r"|CF-NG-[A-Z0-9-]+)(?![A-Za-z0-9])")
# Any other GPU model. Not the watched names; those are handled above.
OTHER = re.compile(r"(?<![A-Za-z0-9])(?:[ABHLTV]\d{2,3}[A-Z]?|GH200|MI\d{3}[A-Z]?|RTX ?\w*\d{4}|\d{4} ?Ti|TPU\w*|Ascend\w*|910[ABC]\d?)(?![A-Za-z0-9])", re.I)
VAGUE = set("""a an the one this that our its same some single multi multiple local internal test target available supported modern recent
gpu gpus accelerator accelerators device devices card cards chip chips hardware machine machines node nodes server servers host hosts
system systems platform environment nvidia cuda datacenter blackwell class sm100 sm103 redacted removed hidden omitted anonymized x xx xxx""".split())
GENERIC = set("gpu gpus accelerator accelerators device devices card cards sm100 sm103 redacted".split())
ATTACHED = VAGUE | set("on with using of and sxm sxm6 nvl nvl8 nvl72 hgx dgx runtime name reported as gb box driver reports sm90 sm100 sm103".split())
WORD = re.compile(r"[A-Za-z0-9]+(?:[._'-][A-Za-z0-9]+)*|[^\sA-Za-z0-9]")


def units(text):
    """Sentences, table rows, list items and code lines. Wrapped lines of one paragraph are joined first."""
    out, para, code = [], [], False

    def flush():
        if para:
            out.extend(s for s in re.split(r"(?<=[.!?;:])\s+(?=[A-Z0-9`*\[(])", " ".join(para)) if s.strip())
            para.clear()
    for line in (text or "").replace("\r", "").split("\n"):
        s = line.strip()
        if s.startswith(("```", "~~~")):
            flush()
            code = not code
        elif code or s.startswith("|"):
            flush()
            out.append(s)
        elif not s or re.match(r"#|[-*+] |\d+[.)] |>|<", s):
            flush()
            if s:
                para.append(s)
        else:
            para.append(s)
    flush()
    return [u for u in out if u]


def words(s):
    return WORD.findall(NAME.sub(lambda m: " " + m[0] + " ", s.replace("**", "")))


def plain(tokens):
    return [t.lower() for t in tokens if re.match(r"[A-Za-z0-9]", t)]


def loose(name, text):
    """Is the name there in any form: other capitals, 8xB300, b300_test? GB300 does not count as B300."""
    return re.search(("(?<!g)" if name[0] == "B" else "") + re.escape(name), text or "", re.I) is not None


def same_but_name(old, new, gone):
    """(names taken out of this sentence, whether the sentence may still name another GPU, see 4), if that is all that changed; else None."""
    a, b = words(old), words(new)
    cut, kept, generic, alias = [], 0, False, False
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            kept += len([w for w in plain(a[i:j]) if not w.isdigit()])
            continue
        out, into = a[i:j], plain(b[k:l])
        names = [t for t in out if NAME.fullmatch(t)]  # a second name cut along with it may still be elsewhere in the post
        rest = [w for w in plain([t for t in out if t not in names]) if w not in ATTACHED and not re.fullmatch(r"\d{1,3}x?|x\d{1,3}", w)]
        if rest or [w for w in into if w not in VAGUE | {"with", "on"} and not re.fullmatch(r"\d{1,3}x?|x\d{1,3}", w)]:
            return None
        if (plain(out) or into) and not names:
            return None
        cut += names
        generic = generic or bool(names and GENERIC & set(into))
        alias = alias or bool("(" in out and ")" in out and not into and set(names) & set(chipnames.WATCH))
    cut = sorted(set(cut) & gone)
    return (cut, generic or alias) if cut and kept >= (1 if generic else MIN_KEPT) else None


def swapped(old, new, gone):
    """{alternate name: chip} if the sentence is the same except that each alternate name became the chip it is said to stand for."""
    a, b = words(old), words(new)
    pairs, kept = {}, 0
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            kept += len(plain(a[i:j]))
            continue
        out, into = a[i:j], b[k:l]
        names = {t for t in out if t in gone and t in chipnames.MAPPING}
        chips = {t for t in into if NAME.fullmatch(t) or OTHER.fullmatch(t)}
        if not names or not chips or chips != {chipnames.MAPPING[n] for n in names}:
            return None
        filler = {"a", "an", "nvidia"}
        if set(plain([t for t in out if t not in names])) - filler or set(plain([t for t in into if t not in chips])) - filler:
            return None
        pairs.update({n: chipnames.MAPPING[n] for n in names})
    return pairs if pairs and kept else None


def deleted(before, after, gone):
    """Sentences with an alternate name that were deleted from a post that otherwise stayed as it was."""
    old, new = units(before), units(after)
    cut = [u for u in old if u not in new]
    if [u for u in new if u not in old] or len(cut) > MAX_CUT or len(new) < MIN_LEFT * len(cut):
        return []
    return [u for u in cut if gone & set(chipnames.WATCH) & set(NAME.findall(u))]


def check_commit(diff):
    """(matches, files deleted that held one of the names). Names must leave the commit on balance, so moved text does not count."""
    count, files = collections.Counter(), []
    for part in re.split(r"(?m)^diff --git ", diff)[1:]:
        path = re.match(r"a/(.+?) b/", part)[1]
        hunks = []
        for hunk in re.split(r"(?m)^@@ .*$", part)[1:]:
            lines = [x for x in hunk.split("\n")[1:] if not x.startswith("\\")]
            old, new = ("\n".join(x[1:] for x in lines if x[:1] != skip) for skip in "+-")
            for sign, text in ((-1, new), (1, old)):
                for n in NAME.findall(text.replace("_", " ")):
                    count[n] += sign
            hunks.append((old, new))
        files.append((path, "\ndeleted file mode" in part.split("\n@@")[0], hunks))
    gone = {n for n, c in count.items() if c > 0 and n in chipnames.WATCH}
    matches, dropped = [], []
    for path, removed, hunks in files:
        if removed:
            names = sorted({n for old, _ in hunks for n in NAME.findall(old)} & gone)
            if names:
                dropped.append({"path": path, "name": names})
            continue
        for old, new in hunks:
            matches += [dict(m, path=path) for m in check(old, new)[0] if m["kind"] != "deleted" and set(m["name"]) & gone]
    return matches, dropped if matches else []


def check_history(row):
    """For a post whose old versions were deleted from its edit history (tracker.history_deleted). One match, or [].

    Passes only if a surviving version names a watched chip and the post now names none, in any form."""
    before, after = row["before"] or "", row["after"] or ""
    names = sorted(set(NAME.findall(before)))
    if not names or not after.strip() or any(loose(n, after) for n in chipnames.WATCH + REAL):
        return []
    line = next((u for u in units(before) if set(chipnames.WATCH) & set(NAME.findall(u))), None) or next(u for u in units(before) if NAME.search(u))
    return [{"kind": "history", "name": names, "before": line, "after": "", **row["history"]}]


def check(before, after):
    if not (after or "").strip():
        return [], "post emptied"
    was, now = set(NAME.findall(before or "")), set(NAME.findall(after))
    gone = {n for n in was if not loose(n, after)}
    if not gone:
        return [], "name still in the post"
    if now - was - {chipnames.MAPPING[n] for n in gone if n in chipnames.MAPPING}:
        return [], "a watched name was added"
    added = bool(now - was)  # then only a swap can pass
    new, matches, other = units(after), [], False
    old_units = set(units(before))
    fresh = [u for u in new if u not in old_units]
    for u in units(before):
        if not gone & set(NAME.findall(u)):
            continue
        for v in fresh:
            pairs = swapped(u, v, gone)
            if pairs:
                matches.append({"kind": "swapped", "name": sorted(pairs), "to": sorted(set(pairs.values())), "before": u, "after": v})
                break
            found = None if added else same_but_name(u, v, gone)
            if found:
                names, other_ok = found
                if not other_ok and (NAME.search(v) or OTHER.search(NAME.sub(" ", v))):
                    other = True
                else:
                    matches.append({"kind": "removed", "name": names, "before": u, "after": v})
                break
    if not matches and not added:
        matches = [{"kind": "deleted", "name": sorted(gone & set(NAME.findall(u))), "before": u, "after": ""} for u in deleted(before, after, gone)]
    return matches, "match" if matches else "another GPU model is named" if other else "sentence cut or rewritten"
