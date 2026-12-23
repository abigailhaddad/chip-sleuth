"""Screenshot a public page with a red box around exact text.

Usage:
  python3 boxshot.py URL OUT.png "text to box" ["more text" ...] [--full | --view] [--wait SECONDS]

Opens URL in headless Chrome (logged out), finds each text string in the rendered page,
wraps the matching text in a red outline, scrolls the first match into view, and saves a
screenshot cropped to the boxed area plus context (or the full page with --full).
Writes OUT.png.json next to it: url, fetched time (UTC), texts, and which were found.
Exits 2 if any text was not found (the screenshot is still saved, for checking).
"""
import datetime as dt
import json
import sys

from PIL import Image, ImageDraw, ImageFont

from playwright.sync_api import sync_playwright

JS = r"""
(texts) => {
  const found = [];
  const norm = s => s.replace(/\s+/g, ' ');
  // also search open shadow roots (e.g. Hugging Face renders diffs inside <diff-view>)
  const roots = [document.body];
  for (let i = 0; i < roots.length; i++)
    roots[i].querySelectorAll('*').forEach(e => { if (e.shadowRoot) roots.push(e.shadowRoot); });
  for (const t of texts) {
    let hit = false;
    let node;
    for (const root of roots) {
    if (hit) break;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while ((node = walker.nextNode())) {
      const pe = node.parentElement;  // skip hidden copies (GitHub code views keep one in a textarea)
      if (!pe || pe.closest('textarea,script,style,[hidden]') || !(pe.offsetWidth || pe.offsetHeight || pe.getClientRects().length)) continue;
      const i = node.nodeValue.indexOf(t);
      if (i < 0) continue;
      const r = document.createRange();
      r.setStart(node, i); r.setEnd(node, i + t.length);
      const span = document.createElement('span');
      span.style.outline = '3px solid #e00';
      span.style.outlineOffset = '2px';
      span.style.borderRadius = '2px';
      span.className = 'boxshot-hit';
      try { r.surroundContents(span); } catch (e) { continue; }
      hit = true; break;
    }
    }
    if (!hit) {  // fall back: an element whose text contains t (across tags)
      const els = [...document.querySelectorAll('td, pre, code, p, li, span, div, h1, h2, h3, a')]
        .filter(e => norm(e.innerText || '').includes(norm(t)))
        .sort((a, b) => (a.innerText.length - b.innerText.length));
      if (els.length) {
        els[0].style.outline = '3px solid #e00'; els[0].style.outlineOffset = '2px';
        els[0].classList.add('boxshot-hit'); hit = true;
      }
    }
    found.push(hit);
  }
  return found;
}
"""


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    full, view = "--full" in sys.argv, "--view" in sys.argv
    wait = float(sys.argv[sys.argv.index("--wait") + 1]) if "--wait" in sys.argv else 2.0
    if "--wait" in sys.argv:
        args.remove(sys.argv[sys.argv.index("--wait") + 1])
    url, out, texts = args[0], args[1], args[2:]
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        pg.goto(url, wait_until="domcontentloaded", timeout=90000)
        pg.wait_for_timeout(int(wait * 1000))
        for label in ("Reject Optional", "Reject all", "Reject All"):  # cookie notices cover the page
            btn = pg.get_by_role("button", name=label)
            if btn.count():
                btn.first.click()
                pg.wait_for_timeout(800)
                break
        found = pg.evaluate(JS, texts)
        hits = pg.locator(".boxshot-hit")
        if full or hits.count() == 0:
            pg.screenshot(path=out, full_page=True)
        elif view:  # what is on screen; safer on long pages that load as they scroll
            hits.first.evaluate("e => e.scrollIntoView({block: 'center'})")
            pg.wait_for_timeout(1500)
            hits.first.evaluate("e => e.scrollIntoView({block: 'center'})")
            pg.wait_for_timeout(300)
            pg.screenshot(path=out)
        else:
            hits.first.scroll_into_view_if_needed()
            sy = pg.evaluate("window.scrollY")  # bounding_box is viewport-relative; clip is page-relative
            boxes = [hits.nth(i).bounding_box() for i in range(hits.count())]
            boxes = [dict(x, y=x["y"] + sy) for x in boxes if x]
            top = max(0, min(x["y"] for x in boxes) - 220)
            bottom = max(x["y"] + x["height"] for x in boxes) + 160
            pg.screenshot(path=out, full_page=True,
                          clip={"x": 0, "y": top, "width": 1280, "height": min(bottom - top, 2400)})
        b.close()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    img = Image.open(out).convert("RGB")
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 30)
    except OSError:
        font = ImageFont.load_default(30)
    band = Image.new("RGB", (img.width, 64), (240, 240, 240))
    ImageDraw.Draw(band).text((20, 15), f"{url}    captured {stamp}", fill=(40, 40, 40), font=font)
    both = Image.new("RGB", (img.width, img.height + 64), (255, 255, 255))
    both.paste(band, (0, 0)); both.paste(img, (0, 64)); both.save(out)
    meta = {"url": url, "fetched_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "texts": texts, "found": found}
    with open(out + ".json", "w") as f:
        json.dump(meta, f, indent=1, ensure_ascii=False)
    print(json.dumps(meta, ensure_ascii=False))
    sys.exit(0 if all(found) else 2)


if __name__ == "__main__":
    main()
