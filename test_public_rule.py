"""Real edits (names of people left out) that the public rule must accept or refuse. Run: python3 test_public_rule.py"""
import public_preview
import public_rule

ACCEPT = [
    ("On one node (8x B30Z, SGLang 0.5.21, TP8/EP8), 13 of 42 unfixed starts hung.", "On one node (8x GPU, SGLang 0.5.21, TP8/EP8), 13 of 42 unfixed starts hung."),
    ("8x NVIDIA B300", "8x NVIDIA GPU"),
    ("- GPU: 8 x NVIDIA B30Z/B300-class", "- GPU: 8 x NVIDIA GPU/NVIDIA GPU"),
    ("Measured on the AIStudio H200 allocation (runtime name `NVIDIA L20X`) with\nBF16 inputs.", "Measured on the AIStudio H200 allocation with BF16\ninputs."),
    ("| SM90, L20X CC 9.0 | driver 570.148.08, cuDNN 9.20 |", "| SM90, CC 9.0 | driver 570.148.08, cuDNN 9.20 |"),
    ("NVIDIA L20D (SM103), PyTorch 2.12.1+cu130, cuDNN Frontend 1.32.0 environment.", "NVIDIA SM103, PyTorch 2.12.1+cu130, cuDNN Frontend 1.32.0 environment."),
    ("- new test: passes on H100 (SM90) and B200 (SM100);", "- new test: passes on H100 (SM90) and a Blackwell GPU (SM100);"),
    ("The accept length dropped from 2.76 to 2.69 on B300/B200.", "The accept length dropped from 2.76 to 2.69."),
    ("Training step time is measured on the reasoning tasks using 72 GB200 GPUs.", "Training step time is measured on the reasoning tasks."),
    ("On **B300/B30Z (SM103), PyTorch 2.14.1+cu130, FlashInfer 0.7.2**, the original fixture reproduced the reported `AttributeError`.", "On a GPU with **PyTorch 2.14.1+cu130, FlashInfer 0.7.2**, the original fixture reproduced the reported `AttributeError`."),
]
SWAP = [  # an alternate name became the chip it is said to stand for
    ("Validation on NVIDIA L20X (SM90), CUDA 12.9, PyTorch 2.9.1:", "Validation on NVIDIA H200 (SM90), CUDA 12.9, PyTorch 2.9.1:"),
    ("Tested on 8x L20D with PyTorch 2.12.1 and CUDA 13.", "Tested on 8x B300 with PyTorch 2.12.1 and CUDA 13."),
    ("The final flat-grid reducer was also JIT-compiled and executed on an L20D.", "The final flat-grid reducer was also JIT-compiled and executed on a B300."),
    ("| Workload | Bounds | L20X (SM90) | B300 (SM103) |", "| Workload | Bounds | H200 (SM90) | B300 (SM103) |"),
]
# Made up: no saved edit since September does this and nothing else.
KEPT = "All tests pass here.\n\nThe kernel is unchanged.\n\nThroughput went up by four percent."
DELETE = [(KEPT + "\n\nEnd to end on 8x L20D with the tiled kernel.", KEPT)]
REFUSE = [
    ("swap to a chip the name is not said to mean", "Tested on 8x L20D with PyTorch 2.12.1 and CUDA 13.", "Tested on 8x B200 with PyTorch 2.12.1 and CUDA 13."),
    ("swap and other words changed", "Tested on 8x L20D with PyTorch 2.12.1 and CUDA 13.", "Tested on 8x B300 with PyTorch 2.13.0 and CUDA 13."),
    ("real name became an alternate one, other text changed", "NVIDIA B30Z / SM103, BF16, 50% sparsity.", "Rerun on NVIDIA B20Z / SM100, BF16, 50% sparsity."),
    ("sentence with a real name deleted", KEPT + "\n\nEnd to end on 8x B300 with the tiled kernel.", KEPT),
    ("sentence deleted and another reworded", KEPT + "\n\nEnd to end on 8x L20D.", KEPT.replace("four", "five")),
    ("post replaced by one word", KEPT + "\n\nEnd to end on 8x L20D.", "deleted"),
    ("a list got shorter", "- **Limitations:** measured on B300/GB200 only.", "- **Limitations:** measured on B300 only."),
    ("one chip swapped for another", "Measured residence was 0.33 s on B200, so 12 chunks sustain 36.", "Measured residence was 0.33 s on L40s, so 12 chunks sustain 36."),
    ("whole sentence deleted", "All tests pass here.\n\nEnd to end on 8x B300 with the tiled kernel.", "All tests pass here."),
    ("sentence rewritten", "It is a real gain on B200; two changes would help.", "It is a real gain where it fires; two changes would help."),
    ("name still in the post in another form", "Run it on the B300 box with these four flags.\n\n`test_b300.py`", "Run it on the box with these four flags.\n\n`test_b300.py`"),
    ("results changed too", "On B200 run r10 passes 126 tests in 86 seconds total.", "On GPU run r11 passes 125 tests in 131 seconds total."),
    ("post emptied", "Measured on 8x B300 with the default settings.", ""),
    ("GB300 is not B300", "Four nodes of GB300 were used for the long run.", "Four nodes of GB300 were used for the long run today."),
]
REDACT = [("Thanks @some-user, see /home/someuser/run.sh or a.b@c.com", "Thanks [account], see /home/[account]/run.sh or [email]"),
         ("https://github.com/someone/repo and https://github.com/NVIDIA/cudnn-frontend", "https://github.com/[account]/repo and https://github.com/NVIDIA/cudnn-frontend"),
         ("ran on somelogin-b300", "ran on somelogin-b300")]

def diff(path, old, new, deleted=False):
    lines = [f"diff --git a/{path} b/{path}"] + ["deleted file mode 100644"] * deleted + [f"--- a/{path}", f"+++ b/{path}", "@@ -1 +1 @@"]
    return "\n".join(lines + ["-" + x for x in old] + ["+" + x for x in new]) + "\n"


REWORDED = diff("README.md", ["The H200 allocation (runtime name `NVIDIA L20X`) used PyTorch 2.12.1 and CUDA 13."], ["The H200 allocation used PyTorch 2.12.1 and CUDA 13."])
GOLDEN = diff("golden.json", ['"gpu": "NVIDIA L20C",'], [], deleted=True)
COMMITS = [  # (what, diff, matching lines, deleted files reported)
    ("a name cut from a line, and a file deleted with it", REWORDED + GOLDEN, 1, 1),
    ("only a file deleted: ordinary cleanup", GOLDEN, 0, 0),
    ("the line moved to another file", REWORDED + diff("b.md", [], ["Runtime name NVIDIA L20X."]), 0, 0),
]

HIST = {"deleted": 2, "versions": 5, "shown_in": "2026-07-18"}
HISTORY = [  # (what, surviving version, post now, matches)
    ("name only in a surviving version", "Tested on NVIDIA L20D, Blackwell SM103.\n\nFixes a crash.", "Fixes a crash.", 1),
    ("a real name counts too", "Runs on 8x GB300.", "Runs on 8 GPUs.", 1),
    ("the post still names a chip", "Ran on B300.", "Ran on GB300.", 0),
    ("the name is still there in another form", "Ran on B300.", "Ran `test_b300.py`.", 0),
]

want = [("removed", ACCEPT), ("swapped", SWAP), ("deleted", DELETE)]
kinds = lambda b, a: {m["kind"] for m in public_rule.check(b, a)[0]}
total = sum(len(x) for x in (ACCEPT, SWAP, DELETE, REFUSE, COMMITS, HISTORY, REDACT))
bad = [f"should be {k}, got {kinds(b, a) or 'nothing'}: {b}" for k, cases in want for b, a in cases if kinds(b, a) != {k}]
bad += [f"should not match ({why}): {b}" for why, b, a in REFUSE if public_rule.check(b, a)[0]]
bad += [f"commit: {why}" for why, d, n, f in COMMITS if tuple(map(len, public_rule.check_commit(d))) != (n, f)]
bad += [f"history: {why}" for why, b, a, n in HISTORY if len(public_rule.check_history({"before": b, "after": a, "history": HIST})) != n]
bad += [f"redact: {public_preview.redact(x)}" for x, want in REDACT if public_preview.redact(x) != want]
print(f"{total - len(bad)} of {total} pass", *bad, sep="\n  ")
raise SystemExit(bool(bad))
