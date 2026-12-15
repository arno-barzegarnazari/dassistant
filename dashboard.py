"""A simple page that shows every run step by step:  python dashboard.py"""
import html
import json
import webbrowser

import config

STYLE = """body{font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:40px auto;padding:0 20px;color:#222;background:#faf8f5}
h1{color:#1f2a44}h1 b{color:#e8772e}details{background:#fff;border:1px solid #e6e0d8;border-radius:8px;margin:10px 0;padding:12px 16px}
summary{cursor:pointer;font-weight:600;color:#1f2a44}.row{display:grid;grid-template-columns:220px 1fr 130px;gap:12px;margin-top:10px;align-items:center}
.bar{height:14px;border-radius:3px;background:#1f2a44;min-width:2px}.failed{background:#c0392b}small{color:#667}.note{grid-column:2/4;margin-top:-8px}"""


def main():
    runs = []
    for file in sorted((config.RUNS / "traces").glob("*.json"), reverse=True):
        run = json.loads(file.read_text(encoding="utf-8"))
        longest = max([s["seconds"] for s in run["steps"]] or [1]) or 1
        rows = "".join(
            f"<div class=row><span>{html.escape(s['step'])}</span><div class='bar {s['status']}' style='width:{100 * s['seconds'] / longest:.0f}%'></div>"
            f"<small>{s['seconds']} s · {s.get('tokens_out', 0)} tokens</small><small class=note>{html.escape(s['note'])}</small></div>"
            for s in run["steps"])
        warnings = "".join(f"<p>⚠️ {html.escape(w)}</p>" for w in run["warnings"])
        runs.append(f"<details{' open' if not runs else ''}><summary>{html.escape(run['label'])}</summary>"
                    f"<small>{run['started']} · {run['seconds']} s in total</small>{rows}{warnings}</details>")
    page = config.RUNS / "dashboard.html"
    page.parent.mkdir(exist_ok=True)
    page.write_text(f"<!doctype html><meta charset=utf-8><title>Dassistant runs</title><style>{STYLE}</style>"
                    f"<h1><b>Das</b>sistant runs</h1>{''.join(runs) or '<p>No runs yet.</p>'}", encoding="utf-8")
    print(f"Saved {page}")
    webbrowser.open(page.as_uri())


if __name__ == "__main__":
    main()
