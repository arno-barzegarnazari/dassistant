"""Dassistant on Telegram. Start with:  python bot.py

This file only handles the conversation: buttons, questions, progress, preview
and the final "Send". The thinking happens in agents/orchestrator.py.

A chat is always in one state:
  empty -> ready -> asking (duration / audience / language / email) -> working -> preview -> sent
"""
import asyncio
import html
import logging
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from telegram import InlineKeyboardButton as Button
from telegram import InlineKeyboardMarkup, LinkPreviewOptions, Update
from telegram.error import BadRequest, NetworkError, TelegramError
from telegram.ext import (Application, ApplicationHandlerStop, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, TypeHandler, filters)

import config
from agents.orchestrator import STAGES, Cancelled, LessonAgent
from agents.package import ICONS, slide_refs, to_markdown
from llm_backend import LLMError, LocalLLM
from tools import mailer
from tools.pdf import make_pdf
from tools.slides import SlideError, read_deck
from tools.trace import Trace

log = logging.getLogger("dassistant")
LANGUAGES = {"en": "English", "hy": "Armenian", "both": "English + Armenian"}
AUDIENCES = ["First-year students", "Undergraduate students", "Master's students", "Working professionals"]
model_lock = asyncio.Lock()  # the laptop runs one job at a time

HELP = """<b>What I can do</b>

/plan – turn your slides into a lesson plan
/research – find useful links. Add a topic if you like: <code>/research BM25 ranking</code>
/status – your file, the current step and any errors
/send – send the latest plan by email (I always ask first)
/cancel – stop what I am doing
/help – this message

<b>Shortcut</b>
<code>/plan 60 | undergraduate students | en | you@example.com</code>
Order: minutes, audience, language (en, hy, both), email.

<b>Good to know</b>
• I read PDF and PPTX files up to 20 MB. I read text, not pictures or scanned pages.
• Classes can be 15 to 180 minutes long.
• I run on a small local model, so a plan takes several minutes. Please check it before teaching."""


@dataclass
class Session:
    state: str = "empty"
    deck: object = None
    brief: dict = None
    duration: int = 0
    audience: str = ""
    language: str = ""
    email: str = ""
    email_answered: bool = False
    agent: LessonAgent = None
    lesson: dict = None       # what the user sees (maybe translated)
    files: list = field(default_factory=list)
    version: int = 0          # changes with every new preview, so old buttons stop working
    revise_target: object = None
    trace: Trace = None
    error: str = ""
    cancel: threading.Event = field(default_factory=threading.Event)


def session(context) -> Session:
    return context.user_data.setdefault("session", Session())


def esc(value, limit=None):
    value = str(value)
    if limit and len(value) > limit:
        value = value[:limit].rsplit(" ", 1)[0] + "…"
    return html.escape(value)


def keyboard(*rows):
    return InlineKeyboardMarkup([[Button(text, callback_data=data) for text, data in row] for row in rows])


async def say(update, text, buttons=None):
    return await update.effective_chat.send_message(
        text, parse_mode="HTML", reply_markup=buttons, link_preview_options=LinkPreviewOptions(is_disabled=True))


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


# ---- /start, /help, /status -------------------------------------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = ("<b>Hi, I'm Dassistant.</b> Send me lecture slides and I'll prepare your class:\n\n"
            "1. You upload a <b>PDF</b> or <b>PPTX</b>\n"
            "2. You tap the length, audience and language\n"
            "3. I write a timed plan with examples, an exercise and useful links\n"
            "4. You check it, and only then I email it\n\n"
            "<b>Example</b>\n<code>RAG.pdf</code> → 60 minutes → undergraduate students\n"
            "🔔 0–5 Opening   📘 5–42 Three topics\n✏️ 42–55 Practice   🎯 55–60 Recap\n\n"
            "Ready? <b>Send me your slides now.</b>")
    with open(config.ROOT / "assets/banner.png", "rb") as picture:
        await update.effective_chat.send_photo(picture, caption=text, parse_mode="HTML")


async def show_help(update, context):
    await say(update, HELP)


async def status(update, context):
    s = session(context)
    names = {"empty": "waiting for slides", "ready": "slides loaded", "asking": "waiting for your answer",
             "working": "working", "preview": "plan ready, not sent", "sending": "sending the email", "sent": "plan sent"}
    ready = await asyncio.to_thread(LocalLLM().is_ready)
    lines = ["<b>Status</b>", f"State: {names.get(s.state, 'waiting for your answer')}",
             f"Local model: {'🟢 running' if ready else '🔴 not running (start_model.bat)'}",
             f"Email: {'test mode (saved, not sent)' if config.EMAIL_DRY_RUN else 'real sending is on'}",
             f"Slides: {esc(s.deck.name)} ({len(s.deck.slides)} slides)" if s.deck else "Slides: none"]
    if s.duration and s.audience:
        lines.append(f"Request: {s.duration} min · {esc(s.audience)} · {LANGUAGES.get(s.language, '?')} · {esc(s.email or 'no email')}")
    if s.trace and s.trace.steps:
        marks = {"ok": "✅", "failed": "⚠️", "running": "⏳"}
        lines += ["", f"<b>Last run</b> ({clock(s.trace.seconds)}, {s.trace.total('calls')} model calls, "
                      f"{s.trace.total('tokens_in')} tokens in, {s.trace.total('tokens_out')} out)"]
        lines += [f"{marks[x['status']]} {esc(x['step'], 50)} · {x['seconds']:.0f}s" for x in s.trace.steps]
        lines += [f"• {esc(w, 150)}" for w in s.trace.warnings]
    lines += ["", f"Last error: {esc(s.error) if s.error else 'none'}"]
    await say(update, "\n".join(lines)[:4000])


# ---- uploading slides --------------------------------------------------------------
async def upload(update, context):
    s, document = session(context), update.message.document
    if s.state in ("working", "sending"):
        return await say(update, "I'm still busy with your last request. Send /cancel to stop it.")
    if (document.file_size or 0) > config.MAX_FILE_MB * 1024 * 1024:
        return await say(update, "This file is over 20 MB, and Telegram does not let bots download it. Please compress it.")
    note = await say(update, "📥 Reading your slides…")
    try:
        with tempfile.TemporaryDirectory() as folder:
            name = Path(document.file_name or "slides.pdf").name
            path = Path(folder) / ("slides" + Path(name).suffix.lower())
            await (await document.get_file()).download_to_drive(path)
            deck = await asyncio.to_thread(read_deck, path, name)
    except SlideError as error:
        s.error = str(error)
        return await note.edit_text(f"⚠️ {esc(error)}\n\nYou can send another file.", parse_mode="HTML")
    except TelegramError as error:
        s.error = f"Download failed: {error}"
        return await note.edit_text("⚠️ The download failed. Please send the file again.")
    last_email = s.email
    context.user_data["session"] = s = Session(state="ready", deck=deck, email=last_email)
    unread = len(deck.slides) - len(deck.readable)
    extra = f"\n{unread} of them have little or no text (pictures), so I can't use those much." if unread else ""
    await note.edit_text(f"✅ <b>{esc(deck.name)}</b>\n{len(deck.slides)} slides read.{extra}\n\nWhat shall I do?",
                         parse_mode="HTML",
                         reply_markup=keyboard([("📝 Plan a lesson", "plan"), ("🔎 Find links", "research")]))


# ---- the four questions ---------------------------------------------------------------
def parse_duration(text):
    match = re.search(r"\d+", text)
    minutes = int(match.group()) if match else 0
    if re.search(r"\d\s*(h|hour|hours|ժամ)\b", text.lower()):
        minutes *= 60
    return minutes if 15 <= minutes <= 180 else None


def parse_language(text):
    text = text.strip().lower()
    return {"english": "en", "armenian": "hy", "hy": "hy", "en": "en", "both": "both", "am": "hy",
            "հայերեն": "hy", "en+hy": "both"}.get(text)


async def plan_command(update, context):
    s = session(context)
    if not s.deck:
        return await say(update, "First send me your lecture slides (PDF or PPTX).")
    if s.state in ("working", "sending"):
        return await say(update, "I'm already working. Send /cancel to stop.")
    s.duration, s.audience, s.language, s.email_answered = 0, "", "", False
    parts = [p.strip() for p in (update.message.text.partition(" ")[2] if update.message else "").split("|")]
    if parts[0]:
        s.duration = parse_duration(parts[0]) or 0
        s.audience = parts[1][:80] if len(parts) > 1 else ""
        s.language = (parse_language(parts[2]) or "") if len(parts) > 2 else ""
        if len(parts) > 3 and mailer.is_address(parts[3]):
            s.email, s.email_answered = parts[3], True
    await ask_next(update, context)


async def ask_next(update, context):
    """Ask for the first missing answer, or start when nothing is missing."""
    s = session(context)
    if not s.duration:
        s.state = "ask_duration"
        await say(update, "<b>1/4 · How long is the class?</b>\nTap, or type the minutes (15–180).",
                  keyboard([(f"{m} min", f"duration:{m}") for m in (45, 60, 75, 90)]))
    elif not s.audience:
        s.state = "ask_audience"
        await say(update, "<b>2/4 · Who are the students?</b>\nTap, or describe them in your own words.",
                  keyboard(*[[(a, f"audience:{i}")] for i, a in enumerate(AUDIENCES)]))
    elif not s.language:
        s.state = "ask_language"
        await say(update, "<b>3/4 · Which language?</b>\nArmenian takes longer, and its quality is lower with a small model.",
                  keyboard([("English", "language:en"), ("Armenian", "language:hy")], [("Both", "language:both")]))
    elif not s.email_answered:
        s.state = "ask_email"
        rows = [[(f"Use {s.email}", "email:last")]] if s.email and len(s.email) < 50 else []
        await say(update, "<b>4/4 · Where should I send it?</b>\nType an email address. I'll show you everything before sending.",
                  keyboard(*rows, [("Skip, just show me the plan", "email:skip")]))
    else:
        await run_plan(update, context)


async def text_message(update, context):
    s, text = session(context), update.message.text.strip()
    if s.state == "ask_duration":
        s.duration = parse_duration(text) or 0
        if not s.duration:
            return await say(update, "Please type a number of minutes between 15 and 180, for example 60.")
        await ask_next(update, context)
    elif s.state == "ask_audience":
        s.audience = text[:80]
        await ask_next(update, context)
    elif s.state == "ask_language":
        s.language = parse_language(text) or ""
        await ask_next(update, context)
    elif s.state in ("ask_email", "ask_new_email"):
        if not mailer.is_address(text):
            return await say(update, f"“{esc(text, 60)}” does not look like an email address. Example: name@aua.am")
        s.email, s.email_answered = text, True
        if s.state == "ask_new_email":
            s.state = "preview"
            return await email_card(update, context)
        await ask_next(update, context)
    elif s.state == "ask_revision":
        await run_revision(update, context, text[:400])
    elif s.state in ("working", "sending"):
        await say(update, "Still working on it. /status shows the details, /cancel stops it.")
    elif s.deck:
        await say(update, "Tap a button, or use /plan, /research or /help.",
                  keyboard([("📝 Plan a lesson", "plan"), ("🔎 Find links", "research")]))
    else:
        await say(update, "Send me your lecture slides (PDF or PPTX) to begin. /help shows everything I can do.")


# ---- running a job with live progress -----------------------------------------------------
async def run_job(update, context, title, stages, work, label):
    """Run work(agent-callback) in a thread while one message shows live progress. Returns None on failure."""
    s = session(context)
    s.state, s.error, s.cancel = "working", "", threading.Event()
    llm = LocalLLM()
    trace = s.trace = Trace(label, llm)
    began, stage_began, times = time.time(), {}, {}
    current = {"stage": None, "detail": ""}

    def on_progress(stage, detail=""):  # called from the worker thread
        now = time.time()
        if stage != current["stage"]:
            if current["stage"]:
                times[current["stage"]] = now - stage_began[current["stage"]]
            stage_began[stage] = now
        current.update(stage=stage, detail=detail)

    def view():
        lines = [f"<b>{title}</b>", ""]
        for key, name in stages:
            if key in times:
                lines.append(f"✅ {name} · {clock(times[key])}")
            elif key == current["stage"]:
                lines.append(f"⏳ <b>{name}</b>" + (f": {current['detail']}" if current["detail"] else "…"))
            else:
                lines.append(f"▫️ {name}")
        return "\n".join(lines) + f"\n\nTime so far: {clock(time.time() - began)}"

    stop = keyboard([("✖ Stop", "cancel")])
    message = await say(update, view(), stop)

    async def refresh():
        while True:
            await asyncio.sleep(4)
            try:
                await message.edit_text(view(), parse_mode="HTML", reply_markup=stop)
            except TelegramError:
                pass  # a missed refresh is harmless

    ticker = asyncio.create_task(refresh())
    result, problem = None, ""
    try:
        async with model_lock:
            if not await asyncio.to_thread(llm.is_ready):
                raise LLMError("The local model is not running. Start it with start_model.bat, wait until it is loaded, then try again.")
            result = await asyncio.to_thread(work, llm, trace, on_progress)
    except Cancelled:
        problem = "Stopped. Your slides are still here."
    except LLMError as error:
        problem = str(error)
    except Exception as error:
        log.exception("job failed")
        problem = f"Something went wrong ({type(error).__name__}). The details are in the runs/traces folder."
    finally:
        ticker.cancel()
        await asyncio.gather(ticker, return_exceptions=True)
    if problem:
        s.error = "" if problem.startswith("Stopped") else problem
        s.state = "preview" if s.lesson else "ready"
        final = f"{'✖' if not s.error else '⚠️'} {esc(problem)}"
        retry = keyboard([("Try again", "plan")]) if not s.lesson else None
    else:
        final, retry = f"✅ <b>Done in {clock(time.time() - began)}</b>", None
    try:
        await message.edit_text(final, parse_mode="HTML", reply_markup=retry)
    except TelegramError:
        await say(update, final, retry)
    return None if problem else result


async def run_plan(update, context):
    s = session(context)
    s.lesson = None
    stages = [x for x in STAGES if x[0] != "translate" or s.language != "en"]

    def work(llm, trace, on_progress):
        s.agent = LessonAgent(llm, s.deck, trace, s.duration, s.audience, s.language, on_progress, s.cancel, s.brief)
        try:
            return s.agent.run()
        finally:
            s.brief = s.agent.brief

    s.lesson = await run_job(update, context, "Preparing your lesson", stages, work, f"plan: {s.deck.name}")
    if s.lesson:
        await preview(update, context)


async def retry_links(update, context):
    s = session(context)

    def work(llm, trace, on_progress):
        s.agent.llm, s.agent.trace = llm, trace
        s.agent.on_progress, s.agent.cancel = on_progress, s.cancel
        return s.agent.retry_links()

    stages = [STAGES[4]] + ([STAGES[-1]] if s.language != "en" else [])
    changed = await run_job(update, context, "Searching for links again", stages, work, "retry links")
    if changed:
        s.lesson = changed
        await preview(update, context)
    else:
        await email_card(update, context)


async def run_revision(update, context, instruction):
    s = session(context)
    stages = [("review", "Rewriting this part")] + ([STAGES[-1]] if s.language != "en" else [])

    def work(llm, trace, on_progress):
        s.agent.llm, s.agent.trace = llm, trace
        s.agent.on_progress, s.agent.cancel = on_progress, s.cancel
        return s.agent.revise(s.revise_target, instruction)

    changed = await run_job(update, context, "Changing your plan", stages, work, "revision")
    if changed:
        s.lesson = changed
        await preview(update, context)
    else:
        await email_card(update, context)


# ---- preview, revise, send --------------------------------------------------------------------
def preview_text(p):
    """A short overview. Details are in folded quotes that open with a tap."""
    proofs = [e for e in p["evidence"] if e["kind"] == "slide"]
    lines = [f"<b>{esc(p['title'])}</b>", f"{p['duration']} min · {esc(p['audience'], 60)}", ""]
    for b in p["blocks"]:
        refs = f" <i>({slide_refs(b['slides'])})</i>" if b["slides"] else ""
        lines.append(f"{ICONS[b['kind']]} <code>{b['start']:>3}–{b['end']:<3}</code> {esc(b['title'], 60)}{refs}")
    lines += ["", "<b>Students will be able to</b>"] + [f"• {esc(g, 140)}" for g in p["objectives"]]
    lines += ["", "<b>Exercise</b>", f"<blockquote expandable>{esc(p['exercise']['task'], 600)}</blockquote>"]
    if p["links"]:
        lines += ["<b>Useful links</b>"]
        lines += [f"• <a href=\"{html.escape(l['url'], quote=True)}\">{esc(l['title'], 70)}</a>" for l in p["links"]]
    else:
        lines += ["⚠️ No links: the web search failed. The rest of the plan is complete."]
    lines += ["", f"🔍 {sum(e['ok'] for e in proofs)} of {len(proofs)} slide quotes were found in your slides."]
    return "\n".join(lines)


async def preview(update, context):
    s = session(context)
    s.state, s.version = "preview", s.version + 1
    folder = config.RUNS / "packages" / s.trace.path.stem
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9]+", "_", (s.agent.lesson or s.lesson)["title"]).strip("_")[:50] or "lesson"
    markdown = folder / f"{name}_lesson_plan.md"
    markdown.write_text(to_markdown(s.lesson), encoding="utf-8")
    s.files = [markdown]
    await say(update, preview_text(s.lesson))
    try:
        s.files.insert(0, await asyncio.to_thread(make_pdf, s.lesson, markdown.with_suffix(".pdf")))
    except Exception as error:  # the plan is still usable as Markdown
        log.exception("pdf failed")
        s.error = f"PDF problem: {type(error).__name__}: {error}"[:200]
        await say(update, "⚠️ I could not create the PDF. The Markdown version will still be emailed.")
        return await email_card(update, context)
    try:
        with open(s.files[0], "rb") as file:
            await update.effective_chat.send_document(file, filename=s.files[0].name, caption="The full plan")
    except TelegramError as error:
        s.error = f"PDF upload: {error}"
        await say(update, "⚠️ The PDF is ready and will be emailed, but Telegram did not accept the upload.")
    await email_card(update, context)


async def email_card(update, context):
    """The last stop before sending: shows exactly what will go out."""
    s = session(context)
    v, mail = s.version, s.lesson["email"]
    files = "\n".join(f"📎 {esc(f.name)}" for f in s.files)
    test = "\n\n<i>Test mode is on: the email will be saved on your computer, not sent.</i>" if config.EMAIL_DRY_RUN else ""
    text = (f"<b>Email preview</b>\n\n<b>To:</b> {esc(s.email or 'no address yet')}\n<b>Subject:</b> {esc(mail['subject'])}\n\n"
            f"<blockquote>{esc(mail['body'], 2500)}</blockquote>\n{files}{test}")
    first = [("✅ Send it", f"send:{v}")] if s.email else [("✉️ Add an email address", f"address:{v}")]
    second = [("✏️ Change the plan", f"revise:{v}")] + ([("✉️ Other address", f"address:{v}")] if s.email else [])
    links = [] if s.lesson["links"] else [[("🔎 Search for links again", f"links:{v}")]]
    await say(update, text, keyboard(first, *links, second, [("✖ Discard", f"discard:{v}")]))


async def send_command(update, context):
    s = session(context)
    if s.state in ("working", "sending"):
        return await say(update, "I'm still working. I'll show you a preview when it's ready.")
    if not s.lesson:
        return await say(update, "There is no plan to send yet. Upload slides and use /plan first.")
    if s.state == "sent":
        await say(update, "This plan was already sent. You can send it again below.")
    s.state = "preview"
    await email_card(update, context)


async def send_now(update, context):
    s = session(context)
    s.state = "sending"  # a second tap is ignored from here on
    mail = s.lesson["email"]
    try:
        with Trace(f"email: {s.lesson['title']}").step("send email") as entry:
            entry["note"] = await asyncio.to_thread(mailer.send, s.email, mail["subject"], mail["body"], s.files)
        s.state = "sent"
        await say(update, f"📬 {esc(entry['note'])}\n\nSend new slides any time.")
    except mailer.MailError as error:
        s.state, s.error = "preview", str(error)
        await say(update, f"⚠️ {esc(error)}\n\nYour plan is safe. Use /send to try again.")


# ---- /research -----------------------------------------------------------------------------------
async def research_command(update, context):
    s = session(context)
    topic = update.message.text.partition(" ")[2].strip()[:100] if update.message else ""
    if s.state in ("working", "sending"):
        return await say(update, "I'm already working. Send /cancel to stop.")
    if not topic and not s.deck:
        return await say(update, "Send me slides first, or add a topic: <code>/research BM25 ranking</code>")
    before = "ready" if s.deck else "empty"

    def work(llm, trace, on_progress):
        agent = LessonAgent(llm, s.deck, trace, on_progress=on_progress, cancel=s.cancel, brief=s.brief)
        if topic:
            return agent.research([topic, f"{topic} tutorial", f"{topic} lecture notes"], topic)
        s.brief = agent.understand()
        names = [c["name"] for c in s.brief["concepts"][:2]]
        return agent.research([s.brief["title"], *[f"{n} {s.brief['title']}" for n in names]])

    stages = [("research", "Searching the web")] if topic else [STAGES[0], STAGES[4]]
    links = await run_job(update, context, "Looking for useful links", stages, work, f"research: {topic or s.deck.name}")
    s.state = "preview" if s.lesson else before
    if links:
        rows = [f"{i}. <a href=\"{html.escape(l['url'], quote=True)}\">{esc(l['title'], 80)}</a>\n{esc(l['why'])}"
                for i, l in enumerate(links, 1)]
        await say(update, "<b>Useful links</b>\n\n" + "\n\n".join(rows))
    elif links is not None:
        s.error = "; ".join(s.trace.warnings) or "No results."
        await say(update, f"⚠️ {esc(s.error)}\n\nPlease try again in a minute.")


# ---- /cancel and buttons ----------------------------------------------------------------------------
async def cancel(update, context):
    s = session(context)
    if s.state == "working":
        s.cancel.set()
        await say(update, "Stopping after the current model answer…")
    else:
        s.state = "preview" if s.lesson else "ready" if s.deck else "empty"
        await say(update, "Okay, cancelled." + (" Your slides are still here: /plan" if s.deck else ""))


async def button(update, context):
    query, s = update.callback_query, session(context)
    action, _, value = query.data.partition(":")
    await query.answer()

    async def lock_choice(text):
        """Replace the buttons with the choice, so the chat reads like a conversation."""
        try:
            await query.edit_message_text(text, parse_mode="HTML")
        except BadRequest:
            pass

    if action == "cancel":
        return await cancel(update, context)
    if action == "plan":
        return await plan_command(update, context)
    if action == "research":
        return await research_command(update, context)
    if action == "duration" and s.state == "ask_duration":
        s.duration = int(value)
        await lock_choice(f"Length: <b>{value} minutes</b>")
        return await ask_next(update, context)
    if action == "audience" and s.state == "ask_audience":
        s.audience = AUDIENCES[int(value)]
        await lock_choice(f"Students: <b>{s.audience}</b>")
        return await ask_next(update, context)
    if action == "language" and s.state == "ask_language":
        s.language = value
        await lock_choice(f"Language: <b>{LANGUAGES[value]}</b>")
        return await ask_next(update, context)
    if action == "email" and s.state == "ask_email":
        s.email_answered = True
        s.email = s.email if value == "last" else ""
        await lock_choice(f"Email: <b>{esc(s.email or 'not now')}</b>")
        return await ask_next(update, context)
    if action == "part" and s.state in ("preview", "ask_revision"):
        s.revise_target, s.state = (value if value == "exercise" else int(value)), "ask_revision"
        return await lock_choice("<b>What should change?</b>\nFor example: “use a simpler example” or “add more about BM25”.")

    # The buttons below belong to one preview. Old previews must not send a newer plan.
    if action in ("send", "address", "revise", "discard", "links"):
        if s.state not in ("preview", "ask_new_email", "ask_revision") or value != str(s.version) or not s.lesson:
            return await say(update, "That button is from an older preview. Use /send to see the current one.")
        await query.edit_message_reply_markup(None)
        if action == "send":
            await send_now(update, context)
        elif action == "links":
            await retry_links(update, context)
        elif action == "address":
            s.state = "ask_new_email"
            await say(update, "Type the email address.")
        elif action == "discard":
            s.lesson, s.files, s.state = None, [], "ready"
            await say(update, "Discarded. Nothing was sent. Use /plan to start again.")
        else:
            rows = [[(f"📘 {b['title'][:45]}", f"part:{i}")] for i, b in enumerate(s.lesson["blocks"]) if b["kind"] == "teach"]
            await say(update, "<b>Which part should I change?</b>", keyboard(*rows, [("✏️ The exercise", "part:exercise")]))


# ---- start-up -----------------------------------------------------------------------------------------
async def only_allowed(update, context):
    if config.ALLOWED_USERS and (not update.effective_user or update.effective_user.id not in config.ALLOWED_USERS):
        raise ApplicationHandlerStop


async def on_error(update, context):
    if isinstance(context.error, NetworkError) and not isinstance(context.error, BadRequest):
        return log.warning("network problem: %s", context.error)
    log.error("unexpected error", exc_info=context.error)
    if isinstance(update, Update) and update.effective_chat:
        await say(update, "⚠️ Something unexpected happened. Please try again, or send /start.")


async def set_menu(app):
    await app.bot.set_my_commands([
        ("plan", "Turn slides into a lesson plan"), ("research", "Find useful links"), ("status", "What is happening"),
        ("send", "Send the plan by email"), ("cancel", "Stop"), ("help", "How to use me")])
    log.info("Dassistant is running as @%s. Press Ctrl+C to stop.", app.bot.username)


def build_app(token, request=None):
    builder = Application.builder().token(token).concurrent_updates(True).post_init(set_menu)
    if request:  # the tests pass a pretend Telegram here
        builder = builder.request(request)
    else:
        builder = builder.read_timeout(40).write_timeout(60).connect_timeout(20)
    app = builder.build()
    app.add_handler(TypeHandler(Update, only_allowed), group=-1)
    for name, handler in {"start": start, "help": show_help, "plan": plan_command, "research": research_command,
                          "status": status, "send": send_command, "cancel": cancel}.items():
        app.add_handler(CommandHandler(name, handler, filters=filters.UpdateType.MESSAGE))
    app.add_handler(MessageHandler(filters.Document.ALL & filters.UpdateType.MESSAGE, upload))
    app.add_handler(MessageHandler(filters.TEXT & filters.UpdateType.MESSAGE, text_message))
    app.add_handler(CallbackQueryHandler(button))
    app.add_error_handler(on_error)
    return app


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its log lines contain the bot token
    if not config.TELEGRAM_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing. Open the .env file and paste your token from @BotFather.")
    build_app(config.TELEGRAM_TOKEN).run_polling(allowed_updates=["message", "callback_query"])
