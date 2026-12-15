"""Turn the lesson package into a designed PDF (HTML + CSS laid out by PyMuPDF)."""
import html
import io
import re
from pathlib import Path

import pymupdf

import config
from agents.package import LABELS, slide_refs

INK, APRICOT, SOFT, GREY = "#1f2a44", "#e8772e", "#fdf1e6", "#6b7280"
KIND_COLORS = {"opening": "#f6b26b", "teach": INK, "practice": APRICOT, "break": "#cfd4de", "recap": "#f6b26b"}

CSS = f"""
@font-face {{ font-family: noto; src: url(NotoSans_400Regular.ttf); }}
@font-face {{ font-family: noto; font-weight: bold; src: url(NotoSans_700Bold.ttf); }}
@font-face {{ font-family: arm; src: url(NotoSansArmenian_400Regular.ttf); }}
@font-face {{ font-family: arm; font-weight: bold; src: url(NotoSansArmenian_700Bold.ttf); }}
* {{ font-family: noto; }}
body {{ margin: 0; font-size: 10pt; line-height: 1.45; color: #222; }}
span.hy {{ font-family: arm; }}
h1 {{ font-size: 21pt; line-height: 1.2; color: {INK}; margin: 0 0 4pt 0; }}
h2 {{ font-size: 13pt; color: {APRICOT}; margin: 15pt 0 4pt 0; }}
h3 {{ font-size: 11pt; color: {INK}; margin: 11pt 0 2pt 0; }}
p {{ margin: 0 0 5pt 0; }}
li {{ margin: 0 0 3pt 0; }}
.meta, .ref {{ color: {GREY}; font-size: 9pt; }}
.time {{ color: {APRICOT}; }}
.box {{ background-color: {SOFT}; padding: 7pt 9pt; margin: 4pt 0 6pt 0; }}
a, a b {{ color: {INK}; }}
"""


def _esc(value):
    """Escape HTML and give Armenian letters their own font."""
    safe = html.escape(str(value)).replace("\n", "<br/>")
    return re.sub(r"[Ա-֏][Ա-֏\s]*", lambda m: f'<span class="hy">{m.group(0)}</span>', safe)


def _body(p):
    t = {k: _esc(v) for k, v in LABELS["hy" if p["language"] == "hy" else "en"].items()}
    out = [f"<h2>{t['summary']}</h2><p>{_esc(p['summary'])}</p>", f"<h2>{t['goals']}</h2><ol>"]
    out += [f"<li>{_esc(g)}</li>" for g in p["objectives"]]
    out += [f"</ol><h2>{t['concepts']}</h2><ul>"]
    out += [f"<li><b>{_esc(c['name'])}</b>: {_esc(c['meaning'])} <span class='ref'>[{slide_refs(c['slides'])}]</span></li>"
            for c in p["concepts"]]
    out += [f"</ul><p><b>{t['before']}:</b> {_esc('; '.join(p['prerequisites']))}</p><h2>{t['plan']}</h2>"]
    for b in p["blocks"]:
        refs = f" <span class='ref'>[{slide_refs(b['slides'])}]</span>" if b["slides"] else ""
        out.append(f"<h3><span class='time'>{b['start']}–{b['end']} {t['min']}</span> &nbsp; {_esc(b['title'])}{refs}</h3>"
                   f"<p>{_esc(b['explain'])}</p>")
        if b.get("example"):
            out.append(f"<div class='box'><b>{t['example']}:</b> {_esc(b['example'])}</div>"
                       f"<p><b>{t['ask']}:</b> {_esc(b['ask'])}</p>")
    out += [f"<h2>{t['exercise']}</h2><p>{_esc(p['exercise']['task'])}</p>",
            f"<div class='box'><b>{t['solution']}:</b><br/>{_esc(p['exercise']['solution'])}</div>", f"<h2>{t['links']}</h2>"]
    out += [f"<p><a href='{html.escape(l['url'], quote=True)}'><b>{_esc(l['title'])}</b></a><br/>{_esc(l['why'])}<br/>"
            f"<span class='ref'>{_esc(l['url'])}</span></p>" for l in p["links"]] or ["<p>–</p>"]
    out.append(f"<h2>{t['proof']}</h2>")
    for e in p["evidence"]:
        mark = t["web"] if e["kind"] == "web" else t["found"] if e["ok"] else t["missing"]
        out.append(f"<p>“{_esc(e['claim'])}” <span class='ref'>({_esc(e['source'])}; {mark})</span></p>")
    out += [f"<p class='meta'>{_esc(n)}</p>" for n in p.get("notes", [])]
    return "".join(out)


def _timeline(page, p, top):
    """The coloured bar under the title: each part is as wide as its share of the minutes."""
    left, right = 50, page.rect.width - 50
    scale = (right - left) / p["duration"]
    font = str(config.ROOT / "assets/fonts/NotoSans_700Bold.ttf")
    for b in p["blocks"]:
        box = pymupdf.Rect(left + b["start"] * scale + 0.8, top, left + b["end"] * scale - 0.8, top + 22)
        color = pymupdf.utils.getColor("white") if b["kind"] in ("teach", "practice") else (0.12, 0.16, 0.27)
        page.draw_rect(box, color=None, fill=tuple(int(KIND_COLORS[b["kind"]][i:i + 2], 16) / 255 for i in (1, 3, 5)))
        label = f"{b['minutes']}′"
        width = pymupdf.Font(fontfile=font).text_length(label, 9)
        if width < box.width:
            page.insert_text((box.x0 + (box.width - width) / 2, top + 14.5), label, fontsize=9,
                             fontname="bold", fontfile=font, color=color)


def make_pdf(p, path):
    """Write the package to `path`. A bilingual package gets the Armenian version after the English one."""
    path = Path(path)
    page_box = pymupdf.paper_rect("a4")
    archive = pymupdf.Archive(str(config.ROOT / "assets/fonts"))
    versions = [p] + ([p["armenian"]] if p.get("armenian") else [])
    result, starts = pymupdf.open(), []
    for v in versions:
        t = LABELS["hy" if v["language"] == "hy" else "en"]
        head = (f"<h1>{_esc(v['title'])}</h1><p class='meta'>{_esc(t['audience'])}: {_esc(v['audience'])} &nbsp;·&nbsp; "
                f"{_esc(t['duration'])}: {v['duration']} {_esc(t['min'])} &nbsp;·&nbsp; {_esc(v['deck'])}</p>")
        # Built in memory: Windows cannot delete a temporary file that the writer still holds open.
        draft = io.BytesIO()
        writer = pymupdf.DocumentWriter(draft)
        header, story = (pymupdf.Story(h, user_css=CSS, archive=archive) for h in (head, _body(v)))
        device = writer.begin_page(page_box)
        _, used = header.place(pymupdf.Rect(50, 62, page_box.width - 50, 250))
        header.draw(device)
        bar_top, top, more = used[3] + 8, used[3] + 34, True
        while more:
            more, _ = story.place(pymupdf.Rect(50, top, page_box.width - 50, page_box.height - 55))
            story.draw(device)
            writer.end_page()
            if more:
                device, top = writer.begin_page(page_box), 55
        writer.close()
        with pymupdf.open("pdf", draft.getvalue()) as part:
            starts.append((len(result), v, bar_top))
            result.insert_pdf(part)
    for start, v, bar_top in starts:
        page = result[start]
        page.insert_image(pymupdf.Rect(50, 24, 160, 49), filename=str(config.ROOT / "assets/wordmark.png"))
        _timeline(page, v, bar_top)
    for i, page in enumerate(result, 1):
        page.insert_text((50, page.rect.height - 28), f"Dassistant  ·  {i} / {len(result)}", fontsize=8, color=(0.42, 0.45, 0.5))
    result.set_metadata({"title": p["title"], "author": "Dassistant"})
    result.save(path, garbage=3, deflate=True)
    result.close()
    return path
