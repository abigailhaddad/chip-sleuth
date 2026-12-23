"""The one list of GPU names, read from chips.yaml (sources and notes are there). Every script imports from here.

MAPPING is what a published source claims each name stands for; it is that source's claim, not something this project has shown.
"""
import re
from pathlib import Path

import yaml

_LIST = yaml.safe_load((Path(__file__).resolve().parent / "chips.yaml").read_text())
MAPPING = {name: d["means"] for name, d in _LIST["alternate"].items()}
UNEXPLAINED = {name: d["note"] for name, d in _LIST["unexplained"].items()}
REAL = _LIST["real"]
GENERATIONS = _LIST["generations"]
LOOK = {*UNEXPLAINED, *(name for name, d in _LIST["alternate"].items() if d.get("look"))}  # always worth a look in the daily email

ALIASES = list(MAPPING)                  # the alternate names
WATCH = ALIASES + list(UNEXPLAINED)      # everything monitors and searches look for
BLACKWELL = {n for n, chip in MAPPING.items() if re.match(r"G?B\d", chip)} - {"L20A"}
# Names that collide with other things (part numbers, ordinary L20 variants), so searches need GPU context
AMBIGUOUS = {n for n in WATCH if n.startswith(("L20", "H20", "M4"))} | {"B20Z"}


def regex(names=WATCH, extra=""):
    """Word-bounded Python regex for the given names (Python re, not git: git on macOS ignores \\b)."""
    body = "|".join(sorted(names, key=len, reverse=True))
    # Non-capturing on purpose: callers use findall(), which must return whole matches.
    return re.compile(r"\b(?:" + body + r")\b" + (("|" + extra) if extra else ""))
