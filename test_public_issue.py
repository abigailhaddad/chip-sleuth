"""Checks on public_issue.py and tracker.removals with made-up posts; no network. Run: python3 test_public_issue.py"""
import datetime as dt
import html
import re

import public_issue as pi
import public_preview
import tracker


def edit(at, who, text):
    return {"editedAt": at, "deletedAt": None, "deletedBy": None, "editor": {"login": who}, "diff": text}


def post(n, who, before, after, at="2026-12-17T04:00:00Z"):
    return {"url": f"https://github.com/o/r/pull/{n}", "author": who, "editor": who, "edited": at, "removed": [], "before": before, "after": after}


def body(rows, now=lambda url: ("", None)):
    public_preview.load, public_preview.commits, pi.body_now = (lambda: rows), (lambda lo, hi: []), now
    return pi.build(dt.date(2026, 12, 14), dt.date(2026, 12, 20))


WEEK = (dt.date(2026, 12, 14), dt.date(2026, 12, 20))
tests = {}
# A bot's later edit must not hide the person's edit (sglang PR 55269 and others, 2026-12).
B = "We ran all the tests on 8x B30Z with driver 580."
A = "We ran all the tests on 8x GPU with driver 580."
node = {"url": "u", "author": {"login": "p"}, "body": A + " Done.", "userContentEdits": {"nodes": [
    edit("2026-12-01T00:00:00Z", "p", B), edit("2026-12-17T01:00:00Z", "p", A), edit("2026-12-17T02:00:00Z", "github-actions", A + " Done.")]}}
tracker.graphql = lambda q, f: {"nodes": [node]}
got = list(tracker.removals(["x"], "2026-12-16"))
tests["a person's edit is kept when a bot edits later"] = [(r["editor"], r["before"], r["after"]) for r in got] == [("p", B, A)]
tests["an edit before the window is not reported"] = not list(tracker.removals(["x"], "2026-12-18"))

subject, text, _ = body([post(1, "secretname", B, A + " Thanks @secretname")])
shown = html.unescape(re.sub(r"<[^>]+>", "", text))
tests["subject"] = subject == "Chip watch: a chip name taken out of a post"
tests["account name only in links"] = "secretname" not in shown
tests["name and change shown"] = "B30Z is an alternate name said to mean the B300" in shown and "B300 is an NVIDIA AI chip from its Blackwell generation" in shown and "“B30Z” became “GPU”" in shown and "8x <del>B30Z</del> <strong>GPU</strong> with driver 580" in text
tests["nothing found, no issue"] = body([])[0] is None
tests["name put back, left out"] = body([post(1, "a", B, A)], lambda u: (B, None))[0] is None
tests["deleted post says so"] = pi.T["offline"] in body([post(1, "a", B, A)], lambda u: ("", "404"))[1]
try:
    body([post(1, "a", B, A)], lambda u: ("", "500"))
    tests["unreadable post stops the issue"] = False
except RuntimeError:
    tests["unreadable post stops the issue"] = True
seven = [post(n, "a", B, A, f"2026-12-17T04:0{n}:00Z") for n in range(1, 8)]
subject, text, _ = body(seven)
tests["a burst leads, with its count and time"] = subject == "Chip watch: 7 posts lost chip names in 6 minutes" and "one account took NVIDIA chip names out of 7 GitHub posts between 04:01 and 04:07" in text
tests["one example, and the full list has every edit"] = text.count("<del>B30Z") == 1 and "/reports/issues/2026-12-14.md" in text and pi.full_list(*WEEK, *pi.gather(*WEEK)[:3]).count("Before:") == 7
two = seven + [post(n, "b", B, A, f"2026-12-17T04:1{n}:00Z") for n in range(1, 6)] + [post(9, "c", B, B.replace("B30Z", "B300"), "2026-12-18T01:00:00Z")]
subject, text, _ = body(two)
tests["two accounts are added up, swaps are not"] = "12 posts" in subject and "two accounts" in text and "In all 12 posts, the post's own author made the change." in text and "In 1 other post, an alternate name" in text and "Names taken out: 12 posts" in text and "chip name: 1 post" in text
tests["a cut list says so"] = "5 of 6 posts shown." in body([post(n, f"p{n}", B, A) for n in range(1, 7)])[1]
import post_ideas
from PIL import Image, ImageDraw
post_ideas.profile = lambda who: (who == "a", f"about {who}")
body(two)
got = list(post_ideas.ideas(*WEEK, pi.gather(*WEEK)[0], []))
tests["post ideas lead with the burst"] = got[0][0] == "Two accounts took chip names out of 12 posts in 14 minutes" and len(got[0][3]) == 2
tests["affiliations count only the accounts that list one"] = "1 of the 3 accounts" in list(post_ideas.affiliations(pi.gather(*WEEK)[0]))[0][1][0]
odd = [post(1, "a", "GPU: 8 x B30Z/B300-class with driver 580.", "GPU: 8 x NVIDIA GPU/NVIDIA GPU with driver 580."), post(2, "a", B + "\nBlackwell only.", A + "\nBlackwell only."),
       post(3, "a", B + "\nBlackwell too.", A + "\nBlackwell too."), post(4, "a", B + "\nOn SM103.", A + "\nOn SM103.")]
public_preview.load = lambda: odd
pi.body_now = lambda url: (next(r["after"] for r in odd if r["url"] == url), None)
got = [x for _, x in post_ideas.odd_finds(pi.gather(*WEEK)[0], [])]
tests["leftovers are found"] = len(got) == 2 and "NVIDIA GPU/NVIDIA GPU" in got[0][0] and "Blackwell" in got[1][0] and "2 posts" in got[1][1][0]
pi.body_now = lambda url: ("Rewritten since.", None)
tests["leftovers fixed since are not reported"] = list(post_ideas.oddities(pi.gather(*WEEK)[0])) == []
im = Image.new("RGB", (600, 3000), "white"); d = ImageDraw.Draw(im); d.rectangle((0, 0, 600, 100), "#eeeeee"); d.rectangle((50, 2000, 300, 2030), outline="#dd0000", width=4)
small = post_ideas.around_box(im)
tests["tall screenshot is cropped around the box"] = small.height < 1400 and any(small.getpixel((100, y))[1] < 50 for y in range(small.height)) and small.getpixel((5, 5)) == (238, 238, 238)
tests["the page counts read naturally"] = "\n1 post. Text" in (body([post(1, "a", B, A)]) and pi.full_list(*WEEK, *pi.gather(*WEEK)[:3]))
tests["Eastern time"] = pi.eastern([{"when": "2026-12-17T04:01:00Z"}, {"when": "2026-12-17T04:16:00Z"}]) == "11:01 pm to 11:16 pm on December 16, Eastern time"
tests["no odd find, no odd section"] = "Odd find" not in body([post(1, "a", B, A)])[1] and post_ideas.odd_one("x", []) is None
real_gh, commit = post_ideas.evidence.gh, [{"repo": "NVIDIA/x", "sha": "1", "matches": [], "dropped": []}]
own = {"name": "hello-world", "fork": False, "size": 0, "created_at": "2017-01-01", "description": "My first"}
def fake(repos):
    post_ideas.evidence.gh = lambda path: (repos if "/repos?" in path else {"author": {"login": "z"}, "commit": {"message": "m"}}, None, None)
    return list(post_ideas.bare_accounts(commit))
got = fake([own, {**own, "name": "x", "fork": True}])
tests["an account with only a hello-world is an odd find"] = len(got) == 1 and "hello-world, it's from 2017, and it's nearly empty. Its description: “My first”." in got[0][1][1][0]
tests["it is only for the owner's copy"] = got[0][0]["public"] is None and post_ideas.odd_one("x", got) is None
tests["an account with real projects is not"] = fake([own, {**own, "name": "engine", "size": 900}]) == [] and fake([{**own, "size": 900}]) == []
post_ideas.evidence.gh = real_gh
import context, said
tests["code that states the pair counts"] = all(said.pairs(x, n) for x, n in [("The driver/scheduler labels this H200 device L20X.", "L20X"), ("# note hard code for h200 as h200 is detected as L20X in aistudio", "L20X"),
    ("8 × NVIDIA B300（设备报告名 L20D，compute capability 10.3）", "L20D"), ("NVIDIA H200, 143771 MiB (reported as `NVIDIA L20X`)", "L20X"), ("4 NVIDIA B300 (B30Z, sm_103a)", "B30Z"), ("Verified on Node_H200 (L20X sm_89)", "L20X")])
tests["a slash or -class does not state the pair"] = not any(said.pairs(x, n) for x, n in [("(B300 / B30Z): the hf backend fails", "B30Z"), ("on L20X/H200 cu129 builds", "L20X"), ("gpu_type: NVIDIA L20X (H200-class)", "L20X")])
tests["every saved line still counts"] = all(r["denies"] or said.pairs(r["line"], r["name"]) for r in said.load())
tests["lists and claims about something else do not"] = not any(said.pairs(x, n) for x, n in [("{'h800': 1024, 'l20y': 1024, 'h200': 1024}", "L20Y"), ('"l20y" in device_name or "h800" in device_name', "L20Y"), ("(?:A800|H200|B300|B30Z|GB200)", "B30Z"), ("'NVIDIA L20X', 'H200', 'x'", "L20X")])
tests["a line that says it is not the chip is a denial"] = said.denies("NVIDIA L20X 141GB (reports as `NVIDIA L20X`; **not** a true H200)", "L20X") and not said.denies("L20X is the H200", "L20X")
some = [{"name": "L20X", "repo": r, "denies": d} for r, d in (("a/a", False), ("b/b", False), ("b/b", True))]
tests["a repository that says both is not counted as agreeing"] = said.agree("L20X", some) == ["a/a"] and said.disagree("L20X", some) == ["b/b"]
context.evidence.gh = lambda path: ([{"number": 7, "html_url": "u", "body": "## Summary\n\nTidies docs.\n\nAlso dropped: files that embed hardware identifiers that should not be published in a public repository.\n\nMore."}], None, None)
tests["the stated reason is quoted whole"] = context.reason({"repo": "a/b", "sha": "1"}) == ("Also dropped: files that embed hardware identifiers that should not be published in a public repository.", 7, "u")
context.evidence.gh = lambda path: ([{"number": 7, "html_url": "u", "body": "Tidies docs."}], None, None)
tests["no reason, nothing quoted"] = context.reason({"repo": "a/b", "sha": "1"}) is None
def tree(kept_too, alias_left=False):
    import base64
    names = [f"g/{d}/{i}.json" for d in "abcd" for i in range(3)]
    def gh(path):
        if "/trees/" in path:
            return {"truncated": False, "tree": [{"path": n} for n in names if "old" in path or not n.startswith("g/a/") and (kept_too or not n.startswith("g/b/"))]}, None, None
        if "/contents/" in path:
            return {"content": base64.b64encode(b"NVIDIA L20D" if alias_left else b"NVIDIA H200").decode()}, None, None
        return {"parents": [{"sha": "old"}]}, None, None
    context.evidence.gh = gh
    return context.kept({"repo": "a/b", "sha": "new", "dropped": [{"path": f"g/a/{i}.json", "name": ["L20X"]} for i in range(3)]})
tests["only the alternate names deleted"] = tree(True) == (12, 3, ["H200"], "g")
tests["not said when others went or an alternate name stayed"] = tree(False) is None and tree(True, True) is None
context.evidence.gh = real_gh
AI = context.MACHINES["AIStudio"]["match"]
tests["platform names"] = bool(re.search(AI, "on `aistudio-workflow_1-x`")) and bool(re.search(AI, "The AIStudio H200 allocation")) and not re.search(AI, "https://aistudio.google.com/apikey")
tests["who made the change"] = pi.by_author([{"who": "a", "author": "a"}] * 3)[0].startswith("In all 3") and pi.by_author([{"who": "a", "author": "b"}]) == [] and "1 of the 2" in pi.by_author([{"who": "a", "author": "a"}, {"who": "a", "author": "b"}])[0]
real = [post(n, "a", B.replace("B30Z", "B300"), A) for n in range(1, 8)]
tests["real names: a burst counts, one does not"] = body(real)[0] is not None and body(real[:1])[0] is None

lo, hi = dt.date(2026, 12, 14), dt.date(2026, 12, 20)
runs = [{"day": f"2026-12-{d}", "gaps": []} for d in range(15, 22)]
ok = {"files": {"day": "2026-12-21", "unread": []}, "heads": dict.fromkeys(tracker.REPOS, "x")}
tests["complete week passes"] = pi.unchecked(lo, hi, ok, runs) == []
tests["a repo whose files were not read holds"] = len(pi.unchecked(lo, hi, ok | {"files": {"day": "2026-12-21", "unread": ["a/b: commits not checked"]}}, runs)) == 1
tests["a commit never read holds, only in its week"] = [len(pi.unchecked(lo, hi, ok | {"file_gaps": [{"day": d, "what": "x"}]}, runs)) for d in ("2026-12-14", "2026-12-18", "2026-12-21", "2026-12-22")] == [0, 1, 1, 0]
tests["a repo with no starting commit holds"] = len(pi.unchecked(lo, hi, ok | {"heads": dict.fromkeys(tracker.REPOS[1:], "x")}, runs)) == 1
tests["missing day holds"] = len(pi.unchecked(lo, hi, ok, runs[1:])) == 1
tests["unchecked repo holds"] = len(pi.unchecked(lo, hi, ok, runs[1:] + [{"day": "2026-12-15", "gaps": ["x: name edits NOT CHECKED (404)"]}])) == 1
tests["stale file check holds"] = len(pi.unchecked(lo, hi, ok | {"files": {"day": "2026-12-20", "unread": []}}, runs)) == 1

import systems
ENV = "GPU 0: NVIDIA L20X\nPython platform : Linux-5.10.134-16.103.al8.x86_64-x86_64-with-glibc2.35\n"
tests["system read"] = systems.read(ENV)[1] == "5.10.134-16.103.al8.x86_64" and systems.system("5.10.134-16.103.al8.x86_64") == "Alibaba Cloud Linux" and set(systems.read(ENV)[0]) == {"L20X"}
tests["system read from a device list"] = bool(systems.read("- Platform: Linux-5.10.134-16.3.al8.x86_64-x86_64-with-glibc2.35\n- CUDA device(s): NVIDIA L20Z, NVIDIA L20Z"))
tests["no system, no count"] = systems.read("GPU 0: NVIDIA L20X") is None and systems.read("Platform: Linux-5.10.134-16.3.al8.x86_64") is None
tests["other systems"] = [systems.system(v) for v in ("5.15.0-124-generic", "5.10.0-1.oe.jd_702.x86_64", "6.6.98-40.4.tl4.x86_64")] == [systems.OTHER, next(m["name"] for m in systems.MARKS if "jd" in m["mark"]), next(m["name"] for m in systems.MARKS if "tl4" in m["mark"])]
fake = [{"url": f"https://github.com/a/b/issues/{n}", "created": "2026-12-01", "chip": "L20X", "version": "5.10.134-1.al8.x86_64", "account": f"a{n // 2}"} for n in range(6)]
real_load, systems.load = systems.load, lambda: fake
all_same = pi.ran_on(["L20X"], lo, hi)
fake[0]["version"] = "5.15.0-1-generic"
mixed = pi.ran_on(["L20X"], lo, hi)
fake[1]["created"] = "2026-12-15"
tests["systems: all, most, new, none"] = "from 3 accounts" in all_same[0] and "All 6 kernels are builds of Alibaba Cloud Linux, which anyone can install." in all_same[0] and "5 of the kernels are" in mixed[0] and len(mixed) == 1 and len(pi.ran_on(["L20X"], lo, hi)) == 2 and pi.ran_on(["H200"], lo, dt.date(2026, 12, 14)) == []
fake[1]["created"] = "2026-12-01"
fake += [dict(fake[2], url=f"https://github.com/a/b/issues/{n}", chip="H20Z", version=v) for n, v in ((7, "5.15.0-1-generic"), (8, "5.15.0-1-generic"))]
tests["other alternate names are mentioned"] = "Another 2 issues name H20Z and show a kernel version, and none of those kernels is a build of Alibaba Cloud Linux. That does not" in pi.ran_on(["L20X"], lo, hi)[0]
fake[-1]["version"] = fake[2]["version"]
tests["and how many are on the same system"] = "and 1 of those kernels" in pi.ran_on(["L20X"], lo, hi)[0].replace("\n", " ")
systems.load = real_load
c = {"repo": "o/r", "sha": "1" * 40, "date": "2026-12-15T00:00:00Z", "subject": "docs: tidy", "changed": 60, "gone": ["L20D", "L20X"], "matches": [{"kind": "removed", "name": ["L20X"], "before": "Ran on L20X here.", "after": "Ran on here.", "path": "a.md"}],
     "dropped": [{"path": f"g/{d}/{n}.json", "name": ["L20X"]} for d in "ab" for n in range(3)]}
text = html.unescape(re.sub("<[^>]+>", "", pi.write(*WEEK, [], [], [c])[1]))
tests["a commit's title, size and every alternate name"] = "a commit titled “docs: tidy” took L20D and L20X out of files in r. It changed 60 files in all." in text and "deleted 6 files, in 2 folders," in text
tests["every saved system post has an account code"] = all(re.fullmatch(r"[0-9a-f]{10}", r.get("account", "")) for r in systems.load())
tests["only systems anyone can install say so"] = systems.note("Alibaba Cloud Linux") != "" and systems.note(systems.OTHER) == "" and all(not systems.note(m["name"]) for m in systems.MARKS if "jd" in m["mark"])

bad = [k for k, ok in tests.items() if not ok]
print(f"{len(tests) - len(bad)} of {len(tests)} pass", *bad, sep="\n  FAILED: " if bad else "")
raise SystemExit(bool(bad))
