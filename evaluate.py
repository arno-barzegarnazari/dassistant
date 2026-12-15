"""Run the real system on real slides and write the results to eval/results.md.

    python evaluate.py examples/sample_slides.pdf --duration 60 --hardware "Laptop, 8 GB RAM, CPU only"

The local model must be running. Emails are never really sent from here.
It also writes examples/sample_output.md and .pdf (the sample teaching package).
"""
import argparse
import os
import platform
import tempfile
from datetime import datetime
from pathlib import Path
from unittest import mock

import config
from agents.orchestrator import LessonAgent
from agents.package import to_markdown
from llm_backend import LocalLLM
from tools import mailer, web_search
from tools.pdf import make_pdf
from tools.slides import SlideError, read_deck
from tools.trace import Trace

args = argparse.ArgumentParser()
args.add_argument("slides")
args.add_argument("--duration", type=int, default=60)
args.add_argument("--audience", default="Undergraduate students")
args.add_argument("--language", default="en", choices=["en", "hy", "both"])
args.add_argument("--hardware", default=f"{platform.system()} {platform.release()}, {os.cpu_count()} CPU threads")


def expect_error(kind, action):
    """The test passes if the action fails with a clear message instead of crashing."""
    try:
        action()
        return False, "no error was raised"
    except kind as error:
        return True, f"Message to the user: “{error}”"


def main():
    a = args.parse_args()
    config.EMAIL_DRY_RUN = True
    llm = LocalLLM()
    if not llm.is_ready():
        raise SystemExit("The local model is not running. Open start_model.bat first.")
    deck, trace = read_deck(a.slides), Trace(f"evaluation: {Path(a.slides).name}", llm)
    print(f"Running on {deck.name} ({len(deck.slides)} slides). This takes several minutes.")
    agent = LessonAgent(llm, deck, trace, a.duration, a.audience, a.language,
                        on_progress=lambda stage, detail="": print(f"  {stage} {detail}"))
    lesson = agent.run()
    out = config.ROOT / "examples" / "sample_output.md"
    out.write_text(to_markdown(lesson), encoding="utf-8")
    pdf = make_pdf(lesson, out.with_suffix(".pdf"))
    receipt = mailer.send("evaluation@example.com", lesson["email"]["subject"], lesson["email"]["body"], [pdf, out])

    rows = []
    minutes = sum(b["minutes"] for b in lesson["blocks"])
    ok = minutes == a.duration and len(lesson["objectives"]) >= 3 and len(lesson["links"]) >= 3 and lesson["exercise"]["task"]
    rows.append(("1. Full run", ok, f"{minutes} of {a.duration} minutes planned, {len(lesson['objectives'])} objectives, "
                 f"1 exercise, {len(lesson['links'])} links, email prepared. {receipt}"))
    quotes = [e for e in lesson["evidence"] if e["kind"] == "slide"]
    found = sum(e["ok"] for e in quotes)
    rows.append(("2. Grounding", found >= len(quotes) / 2, f"{found} of {len(quotes)} quotes were found in the slides (pass mark: half)"))
    with tempfile.TemporaryDirectory() as folder:
        bad = Path(folder) / "broken.pdf"
        bad.write_bytes(b"this is not a pdf")
        rows.append(("3. Bad file", *expect_error(SlideError, lambda: read_deck(bad))))
    rows.append(("4. Missing email", *expect_error(mailer.MailError, lambda: mailer.send("", "x", "x"))))
    broken = mock.Mock(side_effect=ConnectionError("offline"), __name__="search")
    with mock.patch.multiple(web_search, _web=broken, _arxiv=broken, _wikipedia=broken):
        test_trace = Trace("evaluation: web search off", llm)
        links = LessonAgent(llm, deck, test_trace, brief=agent.brief).research(["anything"])
    rows.append(("5. Web search down", links == [] and bool(test_trace.warnings), f"The run continues without links. {test_trace.warnings[0]}"))

    lines = ["# Evaluation results", "", f"- Date: {datetime.now():%Y-%m-%d %H:%M}", f"- Slides: {deck.name} ({len(deck.slides)} slides)",
             f"- Request: {a.duration} minutes, {a.audience}, language {a.language}", f"- Model: {config.LLM_MODEL} at {config.LLM_BASE_URL}",
             f"- Hardware: {a.hardware}", "", "| Test | Result | What happened |", "|---|---|---|"]
    lines += [f"| {name} | {'PASS' if passed else 'FAIL'} | {what} |" for name, passed, what in rows]
    lines += ["", "## Time per step", "", "| Step | Seconds | Tokens in | Tokens out | Note |", "|---|---|---|---|---|"]
    lines += [f"| {s['step']} | {s['seconds']} | {s['tokens_in']} | {s['tokens_out']} | {s['note'].replace('|', '/')} |" for s in trace.steps]
    lines += [f"| **Total** | **{trace.seconds}** | **{trace.total('tokens_in')}** | **{trace.total('tokens_out')}** | {trace.total('calls')} model calls |",
              "", "## Grounding check", "", "| Claim | Source | Checked by code | Checked by me |", "|---|---|---|---|"]
    lines += [f"| {e['claim'].replace('|', '/')} | {e['source']} | {'found' if e['ok'] else 'NOT found'} | |" for e in lesson["evidence"]]
    result = config.ROOT / "eval" / "results.md"
    result.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(f"{'PASS' if p else 'FAIL'}  {n}" for n, p, _ in rows))
    print(f"\nTotal model time: {trace.seconds:.0f}s\nWritten: {result}\n         {out}")


if __name__ == "__main__":
    main()
