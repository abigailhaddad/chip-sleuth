"""Shared helpers. All GitHub access goes through `gh api` (read-only)."""
import json
import os
import re
import subprocess
import time
import urllib.parse
from pathlib import Path

from chipnames import WATCH

DATA = Path(__file__).resolve().parent / "data"
DATA.mkdir(exist_ok=True)
CLOUD = bool(os.environ.get("GITHUB_ACTIONS"))
# post_watch.py's own folder. On GitHub it is in reports/, so the workflow can commit the state; on the Mac it is gitignored.
WATCH_DIR = (DATA.parent / "reports" if CLOUD else DATA) / "post_watch"

# Names/identifiers that are unusual enough to matter on their own.
STRONG = re.compile(
    r"\b(" + "|".join(WATCH + ["B30A"]) + r")\b|GPU-[0-9a-f]{8}-[0-9a-f]{4}-|wlcb|\bna130\b|pciExtDeviceId")
# Ordinary Blackwell / export-variant mentions.
WEAK = re.compile(r"\b(B200|B300|GB200|GB300|SXM6|SM100|SM103|SM120|H800|H20)\b|[Bb]lackwell")


# Locally this project runs as abigailhaddad, whatever account gh has active.
# In GitHub Actions the workflow's own token is already in GH_TOKEN.
ENV = dict(os.environ)
if not os.environ.get("GITHUB_ACTIONS"):
    ENV["GH_TOKEN"] = subprocess.run(["gh", "auth", "token", "--user", "abigailhaddad"],
                                     capture_output=True, text=True, check=True).stdout.strip()


def gh(path):
    """Return (parsed_json or None, next_path or None, error or None)."""
    for attempt in range(12):
        p = subprocess.run(["gh", "api", "-i", path], capture_output=True, env=ENV)
        out = p.stdout.decode("utf-8", "replace")
        head, _, body = out.partition("\r\n\r\n") if "\r\n\r\n" in out else out.partition("\n\n")
        status = head.split()[1] if len(head.split()) > 1 else "?"
        if status == "200":
            m = re.search(r'<https://api\.github\.com/([^>]+)>; rel="next"', head)
            return json.loads(body), (m.group(1) if m else None), None
        if status in ("403", "429") and re.search(r"rate limit", body, re.I):
            time.sleep(min(600, 90 * (attempt + 1)))
            continue
        return None, None, status
    return None, None, "rate-limited"


def quote(ref):
    return urllib.parse.quote(ref, safe="/")


def added_lines(patch):
    return [l[1:] for l in (patch or "").splitlines() if l.startswith("+") and not l.startswith("+++")]
