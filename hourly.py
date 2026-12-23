"""Local hourly check: who removed chip names, plus copies of posts that name them.

Usage: python3 hourly.py [--quiet]     (--quiet: no notification)

Everything goes to data/hourly/ (gitignored): removals.jsonl, saved.jsonl, index.html, seen.txt.
"""
import collections
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys
from html import escape

import monitor
import public_rule

OUT = monitor.ROOT / "data" / "hourly"


def append(name, rows):
    with open(OUT / name, "a") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))


def mailme(subject, body):
    """Queue an email through ~/tools/mailme, which retries until it goes out."""
    subprocess.run(["/usr/bin/python3", str(pathlib.Path.home() / "tools/mailme/mailme.py"), "--job", "chips", "--subject", subject],
                   input=body, text=True, check=True)


def names(text):
    return {m.group(0) for m in monitor.tracker.NAMES.finditer(text or "")}


def name_removers(removals, swaps=False):
    """Edits that took a chip name out without adding one, grouped by who made the edit: {editor: {url: [edits]}}.

    An edit counts only if it took a watched chip name out and put no new watched name in.
    So a B200 -> B300 swap, or an alternate name replaced by the real name, is not counted.
    With swaps=True, an alternate name replaced by the chip it is said to stand for is kept (public_rule.check decides).
    Bot edits are left out, and each post counts once however often it was edited.
    """
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in removals:
        who = r.get("editor") or r["author"]
        if who in monitor.BOTS or who.endswith("[bot]"):
            continue
        if (r["after"] or "").strip() == "deleted":
            continue  # GitHub's placeholder for a deleted version, not an edit
        if names(r["after"]) - names(r["before"]) and not (swaps and public_rule.check(r["before"], r["after"])[0]):
            continue
        by[who][r["url"]].append(r)
    return dict(sorted(by.items(), key=lambda kv: -len(kv[1])))


def email_alert(by):
    import difflib, smtplib
    from email.message import EmailMessage
    env = dict(l.split("=", 1) for l in MAIL_ENV.read_text().splitlines() if "=" in l and not l.startswith("#"))
    addr, pw = env["GMAIL_ADDRESS"].strip().strip('"'), env["GMAIL_APP_PASSWORD"].strip().strip('"')
    lines = ["chip-sleuth watches a set of GitHub repos for posts that name certain NVIDIA chips, by real name (such as B300)",
             "or by an alternate name (such as B30Z). The edits below removed one of those names and were found in the latest hourly check.", ""]
    for who, posts in by.items():
        edits = [e for es in posts.values() for e in es]
        gone = ", ".join(sorted({n for e in edits for n in e["removed"]}))
        lines += [f"{who} took chip names out of {len(posts)} posts without adding any ({gone}), "
                  f"{min(e['edited'] for e in edits)[:16]} to {max(e['edited'] for e in edits)[11:16]} UTC.",
                  f"Profile: https://github.com/{who}", ""]
        shown = list(posts.items())[:25]
        for url, es in shown:
            lines.append(f"  {url}  (removed {', '.join(sorted({n for e in es for n in e['removed']}))})")
        if len(posts) > len(shown):
            lines.append(f"  ({len(shown)} of {len(posts)} posts shown; all are in data/hourly/removals.jsonl)")
        e = edits[0]
        diff = [l for l in difflib.unified_diff((e["before"] or "").splitlines(), (e["after"] or "").splitlines(), lineterm="", n=0)
                if l[:1] in "+-" and l[:3] not in ("+++", "---") and (names(l) or "GPU" in l)][:8]
        lines += ["", f"Example, {e['url']}:"] + [f"  {l[:300]}" for l in diff] + ["", ""]
    lines.append("A removed name can be an ordinary rewrite. Read the edit history before passing it on.")
    msg = EmailMessage()
    msg["Subject"] = "Chip names edited out: " + "; ".join(f"{w} ({len(p)} posts)" for w, p in by.items())
    local = dict(l.split("=", 1) for l in (monitor.ROOT / ".env").read_text().splitlines() if "=" in l)
    msg["From"], msg["To"] = addr, local["ALERT_TO"].strip()
    msg.set_content("\n".join(lines))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(addr, pw)
        s.send_message(msg)


# The Gmail address and app password already set up for the assistant in repos/agents (read at send time, not copied).
MAIL_ENV = pathlib.Path.home() / "Documents" / "repos" / "agents" / ".env"


def page(rows, checked, notes):
    by = collections.defaultdict(list)
    for r in rows:
        by[(r["edited"][:10], r["author"])].append(r)
    body = "".join(
        f"<tr><td>{escape(day)}</td><td>{escape(who)}</td><td>{len(hs)}</td>"
        f"<td>{escape(', '.join(sorted({n for h in hs for n in h['removed']})))}</td>"
        f"<td>{escape(min(h['edited'] for h in hs)[11:16])}-{escape(max(h['edited'] for h in hs)[11:16])}</td>"
        f"<td><a href=\"{escape(hs[0]['url'])}\">example</a></td></tr>"
        for (day, who), hs in sorted(by.items(), key=lambda kv: (kv[0][0], len(kv[1])), reverse=True))
    gaps = "".join(f"<li>{escape(n)}</li>" for n in notes[:20])
    (OUT / "index.html").write_text(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="600"><title>Chip name removals</title><style>
body{{font:15px system-ui,sans-serif;margin:24px}} table{{border-collapse:collapse}}
th,td{{border:1px solid #ccc;padding:5px 9px;text-align:left}} th{{background:#eef1f6}}</style></head><body>
<h1>Edits that removed a chip name</h1><p>Last checked {checked}. Times UTC. Watched repos only.
A removed name can be an ordinary rewrite.</p><table>
<tr><th>Day</th><th>Account</th><th>Posts</th><th>Names</th><th>Time</th><th>Link</th></tr>{body}</table>
<h2>Gaps in the last check ({len(notes)})</h2><ul>{gaps}</ul></body></html>""")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    # The first runs after midnight UTC also look at yesterday.
    days = [str(now.date() - dt.timedelta(days=n)) for n in ((1, 0) if now.hour < 2 else (0,))]
    digest = lambda key: hashlib.sha1(key.encode()).hexdigest()[:16]
    seen = monitor.HashedSet(monitor.lines(OUT / "seen.txt"), digest)
    notes = []
    removals = list(monitor.name_removals(days, days[0], seen, notes))
    append("removals.jsonl", removals)
    copies = list(monitor.capture(days[0], seen, notes))
    append("saved.jsonl", copies)
    (OUT / "seen.txt").write_text("\n".join(sorted(seen.items)) + "\n")

    path = OUT / "removals.jsonl"
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    page(rows, now.strftime("%Y-%m-%d %H:%M UTC"), notes)
    by = name_removers(removals)
    big = [f"{who}: {len(posts)} posts" for who, posts in by.items() if len(posts) >= monitor.ALERT]
    if big and "--quiet" not in sys.argv:
        try:
            email_alert({w: p for w, p in by.items() if len(p) >= monitor.ALERT})
        except Exception as e:  # never lose the alert: queue a short version
            print("email failed:", e)
            mailme("Chip names edited out: " + "; ".join(big), "These accounts edited chip names out of several GitHub posts without adding any:\n\n"
                   + "\n".join(f"- {b}" for b in big) + f"\n\nThe detailed email could not be sent ({type(e).__name__}). The edits are in {OUT / 'removals.jsonl'}.\n"
                   "A removed name can be an ordinary rewrite. Read the edit history before passing it on.")
    try:  # PR 3423 status; email only when it changes
        out = subprocess.run([sys.executable, str(pathlib.Path(__file__).parent / "pr_watch.py")], capture_output=True, text=True, timeout=120).stdout
        if out.startswith("CHANGED") and "--quiet" not in sys.argv:
            log = [json.loads(x) for x in (monitor.ROOT / "data/leads/pr3423/log.jsonl").read_text().splitlines()[-2:]]
            label = {"state": "Status", "merged_at": "Merged at", "head": "Latest commit", "commits": "Number of commits",
                     "comments": "Number of comments", "humans_nvidia": "Commenters with an NVIDIA project role (can include bots)"}
            was, is_ = (log[0] if len(log) == 2 else {}), log[-1]
            mailme("NVIDIA pull request 3423 changed", "The pull request you're watching for chip-sleuth (NVIDIA/cudnn-frontend number 3423) changed since the last check.\n\n"
                   + "\n".join(f"- {t}: {is_.get(k)} (was {was.get(k)})" for k, t in label.items() if was.get(k) != is_.get(k))
                   + "\n\nRead it: https://github.com/NVIDIA/cudnn-frontend/pull/3423")
        print("pr3423:", out.strip()[:200])
    except Exception as e:
        print("pr3423 check failed:", e)
    try:  # new chips: NVIDIA list diffs hourly; the issue sweep runs once per day (yesterday UTC)
        args = [sys.executable, str(pathlib.Path(__file__).parent / "new_chips.py")] + (["--quiet"] if "--quiet" in sys.argv else [])
        out = subprocess.run(args, capture_output=True, text=True, timeout=1800)
        print("new_chips:", (out.stdout + out.stderr).strip()[-300:])
    except Exception as e:
        print("new_chips check failed:", e)
    try:  # papers, files in repos, Hugging Face, offline repos: once per UTC day, sends its own email
        moved = monitor.ROOT / "data/post_watch/moved-to-github"
        if moved.exists():  # it runs on GitHub now; only warn, once a day, if it has stopped
            got = subprocess.run(["gh", "api", "repos/abigailhaddad/chip-sleuth/contents/reports/post_watch/state.json", "-H", "Accept: application/vnd.github.raw"],
                                 capture_output=True, text=True, env=monitor.ENV)
            if got.returncode == 0:
                last = json.loads(got.stdout).get("day", "never")
                if last < str(now.date() - dt.timedelta(days=2)) and moved.read_text().strip() != str(now.date()):
                    moved.write_text(str(now.date()))
                    mailme("Chip watch has stopped on GitHub", f"The daily chip check on GitHub last finished on {last}. Its runs:\n"
                           "https://github.com/abigailhaddad/chip-sleuth/actions/workflows/post-watch.yml\n\nPaste this to Claude to get it fixed.")
        elif "--quiet" not in sys.argv:
            out = subprocess.run([sys.executable, str(pathlib.Path(__file__).parent / "post_watch.py")], capture_output=True, text=True, timeout=3000)
            print("post_watch:", (out.stdout + out.stderr).strip()[-300:])
            if out.returncode:
                mailme("Chip watch crashed", "The daily chip check stopped with an error and will try again next hour:\n\n" + out.stderr.strip()[-800:])
    except Exception as e:
        print("post_watch failed:", e)
    print(now.isoformat(timespec="minutes"), "removals", len(removals), "saved", len(copies), "gaps", len(notes), big)


if __name__ == "__main__":
    main()
