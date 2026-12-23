"""Screenshot each edit in EVENTS.jsonl in GitHub's edit-history dialog (headless Chrome, logged out).

usage: python3 edit_dialogs.py EVENTS.jsonl OUTDIR [N]
For each edit: open the post, open its edit-history menu, click the entry whose timestamp
equals the edit time, expand the dialog, box removed chip names, screenshot the dialog,
add a banner. Writes OUTDIR/manifest.jsonl with the chip names counted as removed/added in the
rendered dialog (struck/removed text minus inserted text), for comparison with api_counts.py.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import chipnames
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

NAMES = [*chipnames.WATCH, "CF-NG-GBZZ3-O-L", "GB300", "GB200", "B300", "B200"]
ET = ZoneInfo("America/New_York")

OPEN = 'button[data-telemetry-action="comments.edit_history.open_menu"], summary:has-text("edited")'

PICK = """(ts) => {
  const items = [...document.querySelectorAll('[role=menuitem]')].filter(e => e.offsetParent);
  const all = items.map(e => { const t = e.querySelector('relative-time,time');
    return [(e.innerText || '').replace(/\\s+/g, ' ').trim(), t && (t.getAttribute('datetime') || '')]; });
  const m = items.find(e => { const t = e.querySelector('relative-time,time');
    return t && (t.getAttribute('datetime') || '').startsWith(ts); });
  if (!m) return {ok: false, all};
  const label = (m.innerText || '').replace(/\\s+/g, ' ').trim();
  m.click(); return {ok: true, label, all};
}"""

MARK = """(names) => {
  const vis = e => e.offsetParent || e.getClientRects().length;
  let dlg = [...document.querySelectorAll('[class*=EditHistoryDialogContainer]')].find(vis);
  let ui = 'new';
  if (!dlg) {
    ui = 'classic';
    dlg = [...document.querySelectorAll('details[open] details-dialog.Box--overlay')]
      .find(e => vis(e) && e.querySelector('.js-rich-diff'));
  }
  if (!dlg) return {ok: false};
  dlg.classList.add('cap-dialog');
  // let the whole edit show: undo height caps and inner scrolling
  for (const e of [dlg, ...dlg.querySelectorAll('*')]) {
    const cs = getComputedStyle(e);
    if (cs.maxHeight !== 'none') e.style.maxHeight = 'none';
    if (/(auto|scroll)/.test(cs.overflowY)) { e.style.overflowY = 'visible'; e.style.height = 'auto'; }
  }
  // put the dialog alone on a blank page so nothing overlaps or fades it
  const st = document.createElement('style');
  st.textContent = '*,*::before,*::after{animation:none!important;transition:none!important}';
  document.head.appendChild(st);
  document.body.appendChild(dlg);
  for (const c of [...document.body.children]) if (c !== dlg) c.style.display = 'none';
  document.body.style.background = 'white'; document.documentElement.style.background = 'white';
  dlg.style.position = 'static'; dlg.style.margin = '0'; dlg.style.transform = 'none'; dlg.style.opacity = '1';
  dlg.style.boxShadow = 'none'; dlg.style.border = '1px solid #d0d7de';
  dlg.style.maxWidth = '1100px'; dlg.style.width = '1100px'; dlg.style.height = 'auto';
  // classic UI marks whole removed/added blocks with .removed/.added; keep outermost only (no double count)
  const outer = els => els.filter(e => !els.some(o => o !== e && o.contains(e)));
  const rem = outer([...dlg.querySelectorAll('del, .js-rich-diff .removed, [class*=wordStylingRemoved], [class*=lineStylingRemoved]')]);
  const add = outer([...dlg.querySelectorAll('ins, .js-rich-diff .added, [class*=wordStylingAdded], [class*=lineStylingAdded]')]);
  const cnt = (els, n) => els.reduce((s, e) => s + ((e.textContent || '').match(
      new RegExp('(?<![A-Za-z0-9])' + n.replace(/[-]/g, '\\\\-') + '(?![A-Za-z0-9])', 'g')) || []).length, 0);
  const removed = {}, added = {};
  for (const n of names) { removed[n] = cnt(rem, n); added[n] = cnt(add, n); }
  let boxed = 0;
  for (const e of rem) {
    if (names.some(n => (e.textContent || '').includes(n))) {
      e.style.outline = '3px solid #e00'; e.style.outlineOffset = '1px'; boxed++;
    }
  }
  const hdr = (dlg.innerText || '').split('\\n').slice(0, 4).join(' | ');
  const t = dlg.querySelector('relative-time,time');
  return {ok: true, ui, removed, added, boxed, header: hdr, shown_time: t && t.getAttribute('datetime')};
}"""


def banner(path, lines):
    im = Image.open(path).convert("RGB")
    W = max(im.width, 1600)
    try:
        f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 28)
    except OSError:  # not a Mac
        f = ImageFont.load_default(28)
    h = 24 + 44 * len(lines)
    out = Image.new("RGB", (W, h + im.height), "white")
    d = ImageDraw.Draw(out)
    d.rectangle([0, 0, W, h], fill=(240, 240, 240))
    for i, ln in enumerate(lines):
        d.text((20, 14 + 44 * i), ln, fill="black", font=f)
    out.paste(im, (0, h))
    out.save(path, optimize=True)


def main():
    events, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else None
    outdir.mkdir(parents=True, exist_ok=True)
    ev = [json.loads(l) for l in events.open()]
    p = sorted(ev, key=lambda e: (e["edited"], e["url"]))[:limit]
    man = open(outdir / "manifest.jsonl", "w")
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(viewport={"width": 1280, "height": 1000}, device_scale_factor=1.5)
        for i, e in enumerate(p, 1):
            url = e["url"]
            m = re.match(r"https://github.com/([^/]+)/([^/]+)/(issues|pull)/(\d+)(?:#issuecomment-(\d+))?", url)
            kind = "issue" if m.group(3) == "issues" else "pr"
            name = f"{i:02d}-{e['editor']}-{m.group(2)}-{kind}{m.group(4)}" + (f"-comment{m.group(5)}" if m.group(5) else "-body") + ".png"
            rec = {"n": i, "file": name, "url": url, "edited": e["edited"], "removed_per_scan": e["removed"]}
            pg = ctx.new_page()
            try:
                pg.goto(url, wait_until="networkidle", timeout=90000)
                a = url.split("#")[1] if "#" in url else None
                scope = pg.locator("#" + a) if a else pg.locator("body")
                scope.locator(OPEN).first.click(timeout=20000)
                pg.wait_for_selector('[role=menuitem] relative-time, [role=menuitem] time', timeout=30000)
                pg.wait_for_timeout(500)
                pick = pg.evaluate(PICK, e["edited"][:19])
                rec["menu"] = pick["all"]
                if not pick["ok"]:
                    rec["error"] = "no menu entry at edit time"
                else:
                    rec["menu_label"] = pick["label"]
                    pg.wait_for_selector('[class*=EditHistoryDialogContainer] [class*=diffContainer], details[open] details-dialog .js-rich-diff', timeout=30000)
                    pg.wait_for_timeout(1000)
                    r = pg.evaluate(MARK, NAMES)
                    rec.update({k: v for k, v in r.items() if k != "ok"})
                    if not r["ok"]:
                        rec["error"] = "dialog not found"
                    else:
                        pg.wait_for_timeout(500)
                        pg.locator(".cap-dialog").first.screenshot(path=str(outdir / name))
                        net = {k: r["removed"][k] - r["added"][k] for k in NAMES if r["removed"][k] - r["added"][k]}
                        rec["net_removed"] = net
                        t = dt.datetime.fromisoformat(e["edited"].replace("Z", "+00:00"))
                        cap = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                        banner(outdir / name, [
                            f"{url}",
                            f"{e['editor']}'s edit at {t:%Y-%m-%d %H:%M:%S} UTC ({t.astimezone(ET):%b %d %I:%M:%S %p} Eastern)",
                            "Red/struck = removed, green = added; removed chip names boxed in red.",
                            f"GitHub edit history, captured {cap}, logged out.  Edit {i} of {len(p)}.",
                        ])
            except Exception as ex:
                rec["error"] = f"{type(ex).__name__}: {str(ex)[:200]}"
            pg.close()
            man.write(json.dumps(rec) + "\n"); man.flush()
            print(i, name, rec.get("error") or rec.get("net_removed"), flush=True)
        b.close()


main()
