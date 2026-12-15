"""The agent: a fixed list of steps, with the model doing one small job at a time.

    understand -> plan -> exercise -> review -> research -> email -> (translate)

What is decided by code, not by the model:
  * minutes          (agents/package.py, so they always add up)
  * slide numbers    (found by searching the deck, so they always exist)
  * links            (from the search engine, so they are never made up)
  * quotes           (looked up in the slides and marked as found / not found)
The review step can send up to two parts back to be written again.
"""
import json
import re
import threading

from agents import prompts
from agents.package import LABELS, schedule
from tools import web_search

STAGES = [
    ("understand", "Understanding the lecture"),
    ("plan", "Writing the timed plan"),
    ("exercise", "Creating the exercise"),
    ("review", "Reviewing and fixing"),
    ("research", "Searching the web"),
    ("email", "Drafting the email"),
    ("translate", "Translating to Armenian"),
]
MAX_REWRITES = 2


class Cancelled(Exception):
    pass


def tidy(value):
    """Remove markdown leftovers from model text, in strings, lists and dicts."""
    if isinstance(value, str):
        return re.sub(r"[ \t]+", " ", re.sub(r"\*\*|__|`|^#+ ", "", value)).strip()
    if isinstance(value, list):
        return [tidy(v) for v in value]
    if isinstance(value, dict):
        return {k: tidy(v) for k, v in value.items()}
    return value


def finish_sentences(value, schema):
    """If an answer hit its length limit, cut it back to the last full sentence."""
    if isinstance(value, str):
        if len(value) >= schema.get("maxLength", 10**9) - 2:
            end = max(value.rfind(mark) for mark in (". ", "! ", "? "))
            return value[: end + 1] if end > len(value) // 2 else value.rsplit(" ", 1)[0] + "…"
        return value
    if isinstance(value, list):
        return [finish_sentences(v, schema["items"]) for v in value]
    if not isinstance(value, dict):
        return value
    return {k: finish_sentences(v, schema["properties"][k]) for k, v in value.items() if k in schema["properties"]}


class LessonAgent:
    def __init__(self, llm, deck, trace, duration=60, audience="university students", language="en",
                 on_progress=None, cancel=None, brief=None):
        self.llm, self.deck, self.trace = llm, deck, trace
        self.duration, self.audience, self.language = duration, audience, language
        self.on_progress = on_progress or (lambda stage, detail="": None)
        self.cancel = cancel or threading.Event()
        self.brief = brief  # result of understand(); reused so a second run is faster
        self.lesson = None  # the English version, always kept as the master copy
        self._translations = {}

    # ---- helpers -------------------------------------------------------------
    def _progress(self, stage, detail=""):
        if self.cancel.is_set():
            raise Cancelled()
        self.on_progress(stage, detail)

    def _ask(self, messages, schema, temperature=0.3, max_tokens=700):
        if self.cancel.is_set():
            raise Cancelled()
        return tidy(finish_sentences(self.llm.generate_json(messages, schema, temperature, max_tokens), schema))

    # ---- step 1 ----------------------------------------------------------------
    def understand(self):
        if self.brief:
            return self.brief
        self._progress("understand")
        with self.trace.step("understand") as log:
            brief = self._ask(prompts.understand(self.deck.outline()), prompts.UNDERSTAND, max_tokens=1100)
            concepts = []
            for c in brief["concepts"]:
                # The model names the idea; the search tool decides which slides teach it.
                slides = self.deck.search(c["name"], 3) or self.deck.search(c["meaning"], 2)
                if slides and c["name"].lower() not in [x["name"].lower() for x in concepts]:
                    concepts.append({**c, "slides": [s.number for s in slides]})
                elif not slides:
                    self.trace.warn(f"Removed the idea “{c['name']}”: no slide mentions it.")
            if not concepts:
                first = self.deck.readable[:3]
                concepts = [{"name": brief["title"], "meaning": brief["summary"], "slides": [s.number for s in first]}]
            concepts.sort(key=lambda c: c["slides"][0])  # follow the order of the lecture (best match first)
            brief["concepts"] = concepts
            log["note"] = f"{len(concepts)} main ideas"
        self.brief = brief
        return brief

    # ---- steps 2 and 3 -----------------------------------------------------------
    def _write_block(self, block, extra=""):
        slides = [self.deck.by_number[n] for n in block["slides"]]
        others = "; ".join(b["title"] for b in self.lesson["blocks"]
                           if b is not block and b["kind"] == "teach" and b["title"])
        answer = self._ask(prompts.block(self.lesson["title"], self.audience, block["minutes"], block["ideas"],
                                         self.deck.excerpts(slides), others, extra), prompts.BLOCK, 0.4, 900)
        block.update(answer)
        block["quote_slide"] = self.deck.find_quote(answer["quote"], slides) or self.deck.find_quote(answer["quote"])

    def _write_exercise(self, extra=""):
        numbers = sorted({n for c in self.brief["concepts"] for n in c["slides"][:1]})[:4]
        ideas = ", ".join(c["name"] for c in self.brief["concepts"][:3])
        slides = [self.deck.by_number[n] for n in numbers]
        minutes = next(b["minutes"] for b in self.lesson["blocks"] if b["kind"] == "practice")
        answer = self._ask(prompts.exercise(
            self.lesson["title"], self.audience, minutes, ideas, self.deck.excerpts(slides, 450), extra),
            prompts.EXERCISE, 0.4, 1200)
        # The model sometimes adds its own numbers or line breaks inside an item: clean them, then number once.
        clean = lambda x: "; ".join(re.sub(r"^\s*[0-9]+[.)]\s*", "", line).strip() for line in x.splitlines() if line.strip())
        number = lambda items: "\n".join(f"{i}. {clean(x)}" for i, x in enumerate(items, 1))
        self.lesson["exercise"] = {"task": answer["situation"] + "\n" + number(answer["questions"]),
                                   "solution": number(answer["answers"])}

    def plan(self):
        brief, words = self.brief, LABELS["en"]
        self._progress("plan", "goals")
        with self.trace.step("goals"):
            ideas = "\n".join(f"- {c['name']}: {c['meaning']}" for c in brief["concepts"])
            goals = self._ask(prompts.goals(brief["title"], ideas, self.audience), prompts.GOALS, max_tokens=900)
        self.lesson = {
            "title": brief["title"], "audience": self.audience, "duration": self.duration, "language": "en",
            "deck": self.deck.name, "summary": brief["summary"], "concepts": brief["concepts"],
            "prerequisites": brief["prerequisites"], "objectives": goals["objectives"], "searches": goals["searches"],
            "blocks": [], "exercise": {}, "links": [], "evidence": [], "notes": [], "email": {},
        }
        parts = schedule(self.duration)
        teach_count = sum(kind == "teach" for kind, _ in parts)
        concepts, clock, done = brief["concepts"], 0, 0
        for kind, minutes in parts:
            block = {"kind": kind, "start": clock, "end": clock + minutes, "minutes": minutes, "slides": [],
                     "title": "", "explain": "", "example": "", "ask": ""}
            clock += minutes
            self.lesson["blocks"].append(block)
            if kind == "teach":
                # Share the ideas evenly between the teaching parts.
                a, b = done * len(concepts) // teach_count, (done + 1) * len(concepts) // teach_count
                mine = concepts[a:max(b, a + 1)]
                done += 1
                block["ideas"] = ", ".join(c["name"] for c in mine)
                per_idea = 4 if len(mine) == 1 else 2
                block["slides"] = sorted({s.number for c in mine
                                          for s in self.deck.search(f"{c['name']} {c['meaning']}", per_idea)})[:5]
                self._progress("plan", f"part {done} of {teach_count}")
                with self.trace.step(f"part {done}: {block['ideas']}"[:80]) as log:
                    self._write_block(block)
                    log["note"] = "slides " + ", ".join(map(str, block["slides"]))
            elif kind == "opening":
                block.update(title=words["opening"], explain=goals["opening"])
            elif kind == "recap":
                block.update(title=words["recap"], explain=goals["recap"])
            elif kind == "break":
                block.update(title=words["brk"], explain=words["rest"])
            else:
                block.update(title=words["practice"],
                             explain="Students solve the exercise below in pairs. Use the last minutes to compare answers.")

    def make_exercise(self):
        self._progress("exercise")
        with self.trace.step("exercise"):
            self._write_exercise()

    # ---- step 4 ------------------------------------------------------------------
    def review(self):
        """Code checks first, then the model as a critic. Weak parts are rewritten, at most two."""
        self._progress("review")
        parts = [b for b in self.lesson["blocks"] if b["kind"] == "teach"]
        problems = {}
        for i, b in enumerate(parts, 1):
            if not b["quote_slide"]:
                problems[i] = "The quote must be copied word for word from one slide."
            elif len(b["example"]) < 60:
                problems[i] = "The example is too short. Show all steps and the result."
        exercise_number = len(parts) + 1
        with self.trace.step("review") as log:
            text = "\n\n".join(f"Part {i} ({b['minutes']} min): {b['title']}\nExplain: {b['explain']}\n"
                               f"Example: {b['example']}" for i, b in enumerate(parts, 1))
            minutes = next(b["minutes"] for b in self.lesson["blocks"] if b["kind"] == "practice")
            text += (f"\n\nPart {exercise_number} ({minutes} min, exercise): {self.lesson['exercise']['task']}\n"
                     f"Solution: {self.lesson['exercise']['solution']}")
            answer = self._ask(prompts.review(self.audience, text), prompts.review_shape(exercise_number), 0.1, 350)
            for p in answer["problems"]:
                if 1 <= p["part"] <= exercise_number:
                    problems[p["part"]] = (problems.get(p["part"], "") + " " + p["fix"]).strip()
            log["note"] = "; ".join(f"part {n}: {why}" for n, why in problems.items())[:300] or "no problems found"
        for count, (number, why) in enumerate(list(problems.items())[:MAX_REWRITES], 1):
            self._progress("review", f"fixing part {number}")
            with self.trace.step(f"rewrite part {number}") as log:
                log["note"] = why[:200]
                if number == exercise_number:
                    self._write_exercise(why)
                else:
                    self._write_block(parts[number - 1], why)

    # ---- step 5 ------------------------------------------------------------------
    def research(self, queries=None, title=None, want=4):
        """Search, then let the model choose by number and explain. Returns [] if the web is down."""
        self._progress("research")
        title = title or self.brief["title"]
        with self.trace.step("research") as log:
            try:
                rows = web_search.search(queries)
            except web_search.SearchError as error:
                log["status"], log["note"] = "failed", str(error)
                self.trace.warn(str(error))
                return []
            listing = "\n".join(f"{i}. {r['title']} ({r['site']}): {r['snippet'][:220]}" for i, r in enumerate(rows, 1))
            want = min(want, len(rows))
            chosen = {}
            if rows:
                answer = self._ask(prompts.links(title, listing, want), prompts.links_shape(len(rows), want), 0.2, 500)
                for pick in answer["picks"]:
                    chosen.setdefault(pick["result"] - 1, pick["why"])
            for i, r in enumerate(rows):  # the model repeated a number: fill up with the next results
                if len(chosen) < want:
                    chosen.setdefault(i, r["snippet"][:160] or "Background reading on the topic.")
            links = [{"title": rows[i]["title"], "url": rows[i]["url"], "site": rows[i]["site"], "why": why}
                     for i, why in chosen.items() if 0 <= i < len(rows)]
            log["note"] = f"{len(links)} links chosen from {len(rows)} live results"
            if len(links) < 3:
                self.trace.warn(f"Only {len(links)} working links were found.")
        return links

    # ---- step 6 ------------------------------------------------------------------
    def write_email(self):
        self._progress("email")
        with self.trace.step("email draft"):
            mail = self._ask(prompts.email(self.lesson["title"], self.audience, self.duration,
                                           "; ".join(self.lesson["objectives"])), prompts.EMAIL, 0.3, 450)
        self.lesson["email"] = {"subject": mail["subject"],
                                "body": f"Dear colleague,\n\n{mail['message']}\n\nBest regards,\nDassistant"}

    def collect_evidence(self):
        """List which claims come from slides and which from the web, and whether code could verify them."""
        evidence = []
        for b in self.lesson["blocks"]:
            if b.get("quote"):
                found = b["quote_slide"]
                evidence.append({"kind": "slide", "claim": b["quote"], "ok": bool(found),
                                 "source": f"S{found}" if found else b["title"]})
        for l in self.lesson["links"][:2]:
            evidence.append({"kind": "web", "claim": f"{l['title']}: {l['why']}", "ok": True, "source": l["site"]})
        self.lesson["evidence"] = evidence

    # ---- step 7 ------------------------------------------------------------------
    def localised(self):
        """Return the package in the requested language: en, hy (Armenian) or both."""
        if self.language == "en":
            return self.lesson
        self._progress("translate")
        with self.trace.step("translate") as log:
            armenian = self._translate_lesson()
            log["note"] = f"{len(self._translations)} sections"
        if self.language == "hy":
            return armenian
        both = {**self.lesson, "armenian": armenian}
        both["email"] = {"subject": self.lesson["email"]["subject"],
                         "body": self.lesson["email"]["body"] + "\n\n———\n\n" + armenian["email"]["body"]}
        return both

    def _translate(self, fields):
        """Translate one small dict of strings. Keeps English if the model fails. Cached for revisions."""
        key = json.dumps(fields, ensure_ascii=False)
        if key not in self._translations:
            schema = prompts.shape(**{k: {"type": "string", "minLength": 1} for k in fields})
            try:
                answer = self._ask(prompts.translate("Armenian", key), schema, 0.2, 300 + 2 * len(key))
                if not re.search(r"[Ա-և]", " ".join(answer.values())):
                    raise ValueError("no Armenian letters")
                self._translations[key] = {k: answer[k] for k in fields}
            except Cancelled:
                raise
            except Exception as error:
                self.trace.warn(f"One section stayed in English (translation failed: {type(error).__name__}).")
                return fields
        return self._translations[key]

    def _translate_lesson(self):
        en, words = self.lesson, LABELS["hy"]
        hy = {**en, "language": "hy"}
        top = self._translate({"title": en["title"], "audience": en["audience"], "summary": en["summary"]})
        hy.update(top)
        hy["objectives"] = list(self._translate({f"g{i}": g for i, g in enumerate(en["objectives"])}).values())
        hy["prerequisites"] = list(self._translate({f"p{i}": g for i, g in enumerate(en["prerequisites"])}).values())
        meanings = self._translate({f"c{i}": c["meaning"] for i, c in enumerate(en["concepts"])})
        hy["concepts"] = [{**c, "meaning": m} for c, m in zip(en["concepts"], meanings.values())]
        fixed = {"opening": words["opening"], "recap": words["recap"], "practice": words["practice"], "break": words["brk"]}
        hy["blocks"] = []
        for number, b in enumerate(en["blocks"], 1):
            self._progress("translate", f"part {number} of {len(en['blocks'])}")
            if b["kind"] == "break":
                hy["blocks"].append({**b, "title": words["brk"], "explain": words["rest"]})
                continue
            keys = ("title", "explain", "example", "ask") if b["kind"] == "teach" else ("explain",)
            done = self._translate({k: b[k] for k in keys})
            hy["blocks"].append({**b, **done, **({"title": fixed[b["kind"]]} if b["kind"] in fixed else {})})
        hy["exercise"] = self._translate(en["exercise"])
        if en["links"]:
            reasons = self._translate({f"l{i}": l["why"] for i, l in enumerate(en["links"])})
            hy["links"] = [{**l, "why": w} for l, w in zip(en["links"], reasons.values())]
        hy["email"] = self._translate(en["email"])
        return hy

    def retry_links(self):
        """Search again for a finished plan, without rewriting the rest."""
        self.lesson["links"] = self.research(self.lesson["searches"])
        self.lesson["notes"] = list(self.trace.warnings)
        self.collect_evidence()
        return self.localised()

    # ---- the full run and later changes ---------------------------------------------
    def run(self):
        self.understand()
        self.plan()
        self.make_exercise()
        self.review()
        self.lesson["links"] = self.research(self.lesson["searches"])
        self.write_email()
        self.collect_evidence()
        self.lesson["notes"] = list(self.trace.warnings)
        return self.localised()

    def revise(self, target, instruction):
        """Rewrite one part after the user's comment. target is a block index, or 'exercise'."""
        self._progress("review", "applying your comment")
        with self.trace.step(f"user revision: {target}") as log:
            log["note"] = instruction[:200]
            if target == "exercise":
                old = self.lesson["exercise"]["task"]
                self._write_exercise(f"Change the old version as the lecturer asks. Old version: {old[:500]} "
                                     f"Request: {instruction}")
            else:
                block = self.lesson["blocks"][target]
                self._write_block(block, f"Change the old version as the lecturer asks. Old explanation: "
                                         f"{block['explain'][:400]} Request: {instruction}")
        self.collect_evidence()
        return self.localised()
