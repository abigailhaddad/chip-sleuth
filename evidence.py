"""Screenshots, Wayback copies and the HTML email for post_watch.py.

A finding is a dict:
  title, url      what it is and where
  facts           lines of plain text shown under the title
  quotes          [(label, text)] shown as quoted blocks
  shots           [(url, [texts to box], caption)] taken with boxshot.py, logged out
  edits           [{url, editor, edited, removed}] shown as GitHub's own edit-history dialog
  changes         matches from public_rule.py: the sentence, with the name crossed out
  routine         True if it is probably ordinary, so it gets one line
  save            [(url, [texts the archived copy must contain])], or just urls; see archive.py
"""
import concurrent.futures as cf
import datetime as dt
import html
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import archive
from common import WATCH_DIR, gh

HERE = Path(__file__).resolve().parent
MAX_SHOTS, SAVE_SECONDS = 24, 720
TAG = "Chip watch (private)"
REPO_FILES = "https://github.com/abigailhaddad/chip-sleuth/blob/main/"


def account(login):
    """One line about a GitHub account, from its public profile only."""
    u, _, err = gh(f"users/{login}")
    if err:
        return f"{login}: profile not readable ({err})"
    said = [f"{k}: {u[f]}" for k, f in (("name", "name"), ("company", "company"), ("location", "location"), ("bio", "bio")) if u.get(f)]
    return (f"Account {login} (https://github.com/{login}): {'; '.join(said) or 'profile is blank'}; created {u['created_at'][:10]}; "
            f"{u['public_repos']} public repos, {u['followers']} followers")


def boxshot(job):
    url, texts, caption, out = job
    p = subprocess.run([sys.executable, str(HERE / "boxshot.py"), url, str(out), *texts, "--view", "--wait", "6"], capture_output=True, text=True, timeout=180)
    return (out, caption, url) if out.exists() and p.returncode == 0 else None


def collect(findings, folder, gaps):
    """Fill in f['images'] = [(path, caption, url)] and f['saved'] = [(url, its record in archive.py's queue)]."""
    folder.mkdir(parents=True, exist_ok=True)
    jobs = [(f, (u, t, c, folder / f"{i:02d}-{j}.png")) for i, f in enumerate(findings) for j, (u, t, c) in enumerate(f.get("shots", []))]
    if len(jobs) > MAX_SHOTS:
        gaps.append(f"{MAX_SHOTS} of {len(jobs)} screenshots taken")
    for f in findings:
        f["save"] = [(s, []) if isinstance(s, str) else tuple(s) for s in f.get("save", [])]
    urls = list(dict.fromkeys(u for f in findings for u, _ in f["save"]))
    archive.add([(u, need, f["title"]) for f in findings for u, need in f["save"]])
    events = [dict(e, i=i) for i, f in enumerate(findings) for e in f.get("edits", [])][:15]
    with cf.ThreadPoolExecutor(3) as shots, cf.ThreadPoolExecutor(1) as saves, cf.ThreadPoolExecutor(1) as dialogs:
        def dialog(e):
            d = folder / f"edit-{e['i']:02d}-{re.sub('[^0-9]', '', e['edited'])}"
            d.mkdir(exist_ok=True)
            (d / "events.jsonl").write_text(json.dumps(e) + "\n")
            subprocess.run([sys.executable, str(HERE / "edit_dialogs.py"), str(d / "events.jsonl"), str(d)], capture_output=True, timeout=240)
            return next(iter(d.glob("*.png")), None)
        taken = [shots.submit(boxshot, j) for _, j in jobs[:MAX_SHOTS]]
        saving = saves.submit(archive.run, SAVE_SECONDS, only=set(urls))
        shown = [dialogs.submit(dialog, e) for e in events]

        def result(fut, what):
            try:
                got = fut.result()
            except Exception:
                got = None
            if not got:
                gaps.append(what)
            return got
        for f in findings:
            f["images"] = []
        for (f, j), fut in zip(jobs, taken):
            got = result(fut, f"screenshot failed: {j[0]}")
            f["images"] += [got] if got else []
        for e, fut in zip(events, shown):
            got = result(fut, f"edit-history screenshot failed: {e['url']}")
            findings[e["i"]]["images"] += [(got, f"GitHub's edit history: {e['editor']}, {e['edited'][:16].replace('T', ' ')} UTC", e["url"])] if got else []
        result(saving, "the Wayback Machine step stopped early; it continues in later runs")
    queue = archive.load()
    for f in findings:
        f["saved"] = [(u, queue[u]) for u, _ in f["save"]]
    left = [u for u in urls if queue[u]["status"] != "ok"]
    if left:
        gaps.append(f"{len(left)} of {len(urls)} Wayback copies are not confirmed yet (marked above); {archive.AGAIN}")


def jpeg(path):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if im.width > 1500:
        im = im.resize((1500, im.height * 1500 // im.width))
    if im.height > 2400:  # very long posts: keep the top; the full picture stays on disk
        im = im.crop((0, 0, im.width, 2400))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=82)
    return out.getvalue()


def link(url, text=None):
    return f'<a href="{html.escape(url)}">{html.escape(text or url)}</a>'


def text_html(line):
    return re.sub(r"https?://[^\s<)]+", lambda m: f'<a href="{m[0]}">{m[0]}</a>', html.escape(line, quote=False))


def render(sections, note, tail):
    """(html, [image bytes]) for [(section title, findings)]."""
    images, out = [], ['<div style="font:15px/1.5 -apple-system,Helvetica,Arial,sans-serif;max-width:800px;color:#1a1a1a">']
    out += [note] if note else []
    for title, found in sections:
        out.append(f'<h2 style="font-size:19px;border-bottom:1px solid #ccc;margin-top:32px">{html.escape(title)} ({len(found)})</h2>')
        for f in found:
            out.append(f'<h3 style="font-size:16px;margin-bottom:4px">{link(f["url"], f["title"])}</h3><ul>')
            out += [f"<li>{text_html(x)}</li>" for x in f.get("facts", [])] + ["</ul>"]
            for label, q in f.get("quotes", []):
                out.append(f'<p style="margin:8px 0 2px"><b>{html.escape(label)}</b></p><blockquote style="margin:0;padding:6px 12px;border-left:3px solid #999;'
                           f'background:#f6f6f6;white-space:pre-wrap;font-size:13px">{html.escape(q)}</blockquote>')
            for path, caption, url in f.get("images", []):
                from PIL import Image
                w, h = Image.open(path).size
                if h * min(1, 1500 / w) > 2400:
                    caption += f" [cut off here; full image: {path}]"
                out.append(f'<p style="margin:16px 0 4px">{html.escape(caption)} ({link(url, "source")})</p>'
                           f'<img src="cid:img{len(images)}" style="width:100%;max-width:800px;border:1px solid #bbb">')
                images.append(jpeg(path))
            if f.get("saved"):
                out.append('<p style="margin:12px 0 2px"><b>Archived copies</b></p><ul>')
                out += [f"<li>{link(r['copy'] or u)}<br><span style=\"color:{'#555' if r['status'] == 'ok' else '#b00'}\">{html.escape(archive.describe(r))}</span></li>"
                        for u, r in f["saved"]] + ["</ul>"]
    out.append(f'<p style="color:#555;font-size:13px;margin-top:28px;white-space:pre-wrap">{html.escape(tail)}</p></div>')
    return "\n".join(out), images


def md(text):
    """Plain text made safe inside a Buttondown body: no Markdown, no HTML, no {{ }} template code. Web addresses become links."""
    def plain(t):
        t = html.escape(t, quote=False)
        return re.sub(r"[\\`*_{}\[\]#|~$!>+-]", lambda m: f"&#{ord(m[0])};", t)
    parts = re.split(r"(https?://[^\s<>\")]+)", text)
    return "".join(f'<a href="{html.escape(p)}">{plain(p)}</a>' if i % 2 else plain(p) for i, p in enumerate(parts))


def quoted(label, text, most=500):
    """A label and a quotation, cut at `most` characters."""
    text = re.sub(r"\r\n?", "\n", text)
    joined = re.sub(r"(?<=\S)\n(?!\s*(?:[-*#|>]|\d+\.|\n))\s*", " ", text[:most])  # undo hard line breaks inside a paragraph
    lines = [md(l.strip()) for l in joined.splitlines() if l.strip()]
    return [f"{md(label)}" + (f" (first {most} of {len(text):,} characters)" if len(text) > most else "") + ":", "\n".join(f"> {l}<br>" for l in lines)] if lines else []


def markdown(head, worth, routine, missed, notes, checked, late):
    """The daily email as a Buttondown body: what is worth a look, what is probably routine, what could not be checked, then the small print."""
    import public_issue
    t = public_issue.T["daily"]
    a = lambda url, text: f'<a href="{html.escape(url)}">{md(text)}</a>'
    out = [head]
    if worth:
        out.append(f"## {t['worth']}")
    for f in worth:
        out.append(f"### {a(f['url'], f['title'])}")
        out += [public_issue.struck(m) for m in f.get("changes", [])]
        out.append("\n".join(f"- {md(' '.join(x.split()))}" for x in f.get("facts", [])))
        for label, q in f.get("quotes", []):
            out += quoted(label, q)
        if f.get("images"):
            out.append(f"{t['screenshots']}: " + " · ".join(a(f"{REPO_FILES}{Path(p).resolve().relative_to(HERE)}", c) for p, c, u in f["images"]))
        if f.get("saved"):
            good = [(u, r) for u, r in f["saved"] if r["status"] == "ok"]
            bad = len(f["saved"]) - len(good)
            out.append(f"{t['archived']}: " + " · ".join([a(r["copy"] or u, re.sub(r"^https?://(?:www\.)?", "", u)[:60]) for u, r in good] + ([t["unsaved"].format(n=bad)] if bad else [])))
    if routine:
        out += [f"## {t['routine']}", t["routine_note"]]
        for f in routine:
            said = next((q for _, q in f.get("quotes", []) if q.strip()), "")
            said = " ".join(re.sub(r"[|*#>`]+|<[^>]*>", " ", said).split()).lstrip("- ")
            out.append(f"**{a(f['url'], f['title'])}**" + (f"<br>{md(said[:160])}{'…' if len(said) > 160 else ''}" if said else ""))
    if missed:
        out += [f"## {t['missed']}", "\n".join(f"- {md(g)}" for g in missed[:20])] + ([t["missed_shown"].format(shown=20, n=len(missed))] if len(missed) > 20 else [])
    out += ["---", md(checked)] + [md(n) for n in notes] + ([t["late"] + " " + " · ".join(a(u, re.sub(r".*/web/\d+/(?:https?://)?", "", u)[:60]) for u in late)] if late else [])
    return "\n\n".join(x for x in out if x)


def shrink(findings):
    """Turn the screenshots into JPEGs, which are what the workflow commits."""
    from PIL import Image
    for f in findings:
        for i, (path, caption, url) in enumerate(f.get("images", [])):
            path, small = Path(path), Path(path).with_suffix(".jpg")
            im = Image.open(path).convert("RGB")
            if im.width > 1800:
                im = im.resize((1800, im.height * 1800 // im.width))
            im.crop((0, 0, im.width, min(im.height, 16000))).save(small, "JPEG", quality=80)
            f["images"][i] = (small, caption, url)


def buttondown(subject, body, edition):
    """Make a Buttondown draft and send one test copy, to PREVIEW_TO only. This never sends to subscribers:
    mode is always "draft", topic_mail refuses to send an edition ending in -example, and the tag has no subscribers."""
    import topic_mail
    to = os.environ["PREVIEW_TO"].strip()
    if not re.fullmatch(r"[^\s,;@]+@[^\s,;@]+", to):
        raise ValueError("PREVIEW_TO must be exactly one address")
    (WATCH_DIR / "last-email.md").write_text(body)
    got = topic_mail.send(TAG, " ".join(subject.split()), body, f"{edition}-example", mode="draft", preview_to=[to])
    if got["status"] != "draft":
        raise RuntimeError(f"expected a draft, Buttondown says {got['status']}")
    print("Buttondown:", got["action"], got["status"])


def send(subject, sections, note, plain, tail, deliver=True):
    import smtplib
    from email.message import EmailMessage
    page, images = render(sections, note, tail)
    env = lambda p: {k.strip(): v.strip().strip('"') for k, v in (l.split("=", 1) for l in p.read_text().splitlines() if "=" in l and not l.startswith("#"))}
    if not deliver:
        login, to = {"GMAIL_ADDRESS": "unsent@example.invalid"}, "unsent@example.invalid"
    else:
        import hourly
        login, to = env(hourly.MAIL_ENV), env(HERE / ".env")["ALERT_TO"]
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = " ".join(subject.split()), f"Chip watch <{login['GMAIL_ADDRESS']}>", to
    msg.set_content(plain)
    msg.add_alternative(page, subtype="html")
    for i, data in enumerate(images):
        msg.get_payload()[1].add_related(data, "image", "jpeg", cid=f"<img{i}>", filename=f"screenshot-{i + 1:02d}.jpg", disposition="inline")
    folder = WATCH_DIR / "emails"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{dt.datetime.now():%Y-%m-%d-%H%M%S}.eml").write_bytes(bytes(msg))
    if not deliver:
        print("built, not sent:", subject, len(images), "images", len(bytes(msg)) // 1024, "KB")
        return
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=120) as s:
        s.login(login["GMAIL_ADDRESS"], login["GMAIL_APP_PASSWORD"])
        s.send_message(msg)
    print("sent", subject, len(images), "images", len(bytes(msg)) // 1024, "KB")
