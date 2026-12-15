"""Run with:  python -m unittest   (no model, no Telegram and no internet needed)"""
import itertools
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx
import pymupdf
from telegram import Update

import bot
import config
from agents.orchestrator import LessonAgent
from agents.package import schedule, to_markdown
from llm_backend import LocalLLM
from tests.fakes import QUOTES, FakeLLM, FakeTelegram
from tools import mailer, web_search
from tools.pdf import make_pdf
from tools.slides import SlideError, read_deck
from tools.trace import Trace

SLIDES = ["Issues with parametric language modeling\n" + QUOTES["Issues"] + "\nHallucinations and attribution problems",
          "Sparse retrieval\nFast, an inverted index can be used. BM25 scores words.\n" + QUOTES["Sparse"],
          "Dense representations\nAverage the word embeddings of a passage to get one vector for the document",
          "Naive RAG\n" + QUOTES["Naive"]]
RESULTS = [{"title": f"Page {i}", "url": f"https://site{i}.edu/rag", "site": f"site{i}.edu", "snippet": "About RAG."}
           for i in range(1, 6)]


REAL_SEARCH = web_search.search


def make_slides(path):
    with pymupdf.open() as doc:
        for text in SLIDES:
            doc.new_page().insert_text((50, 80), text, fontsize=12)
        doc.save(path)
    return Path(path)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for target, value in ((("config.RUNS"), self.folder / "runs"), ("config.EMAIL_DRY_RUN", True),
                              ("config.ALLOWED_USERS", set()), ("bot.LocalLLM", FakeLLM)):
            patch = mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch("tools.web_search.search", return_value=RESULTS)
        self.search = patch.start()
        self.addCleanup(patch.stop)
        self.pdf = make_slides(self.folder / "deck.pdf")

    def agent(self, **options):
        llm = FakeLLM()
        return LessonAgent(llm, read_deck(self.pdf), Trace("test", llm), **options)


class SlideTests(Base):
    def test_search_returns_the_right_slide(self):
        deck = read_deck(self.pdf)
        self.assertEqual(deck.search("BM25 inverted index")[0].number, 2)
        self.assertEqual(deck.search("embedding vector")[0].number, 3)
        self.assertEqual(deck.search("volcano"), [])

    def test_quote_check(self):
        deck = read_deck(self.pdf)
        self.assertEqual(deck.find_quote(QUOTES["Issues"]), 1)
        self.assertIsNone(deck.find_quote("BM25 was invented by a group of cats in 1905"))

    def test_bad_files_give_a_clear_message(self):
        for name, content in (("broken.pdf", b"not a pdf"), ("empty.pdf", b""), ("notes.txt", b"hi"), ("x.pptx", b"zip?")):
            path = self.folder / name
            path.write_bytes(content)
            with self.subTest(name), self.assertRaises(SlideError):
                read_deck(path)

    def test_powerpoint(self):
        from pptx import Presentation
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = "Word vectors"
        slide.placeholders[1].text = "Similar words get similar vectors in the embedding space"
        deck.save(self.folder / "a.pptx")
        self.assertEqual(read_deck(self.folder / "a.pptx").search("embedding")[0].title, "Word vectors")


class AgentTests(Base):
    def test_minutes_always_add_up(self):
        for total in range(15, 181):
            self.assertEqual(sum(m for _, m in schedule(total)), total)

    def test_full_package(self):
        agent = self.agent(duration=60, audience="undergraduates")
        lesson = agent.run()
        self.assertEqual(lesson["blocks"][-1]["end"], 60)
        self.assertTrue(all(1 <= n <= 4 for b in lesson["blocks"] for n in b["slides"]))
        self.assertTrue({l["url"] for l in lesson["links"]} <= {r["url"] for r in RESULTS})
        self.assertGreaterEqual(len(lesson["links"]), 3)
        self.assertIn("\n2. Explain what BM25", lesson["exercise"]["task"])  # numbered once, not "2. 2."
        self.assertIn("rewrite part 2", [s["step"] for s in agent.trace.steps])
        text = to_markdown(lesson)
        for heading in ("Learning objectives", "Timed plan", "Exercise", "Useful links", "Where the claims come from"):
            self.assertIn(heading, text)
        self.assertGreater(len(pymupdf.open(make_pdf(lesson, self.folder / "o.pdf"))), 0)

    def test_search_failure_does_not_stop_the_plan(self):
        self.search.side_effect = web_search.SearchError("Web search is not reachable right now.")
        lesson = self.agent().run()
        self.assertEqual(lesson["links"], [])
        self.assertIn("not reachable", " ".join(lesson["notes"]))

    def test_backup_search_engines(self):
        rows = lambda site: lambda query, n: [{"title": f"{query} {i}", "url": f"https://{site}/{query}{i}", "snippet": ""} for i in range(n)]
        with mock.patch.multiple(web_search, _web=mock.Mock(side_effect=OSError, __name__="_web"), _arxiv=rows("arxiv.org"),
                                 _wikipedia=rows("en.wikipedia.org"), is_live=lambda url: True), mock.patch("time.sleep"):
            sites = [r["site"] for r in REAL_SEARCH(["a", "b", "c"])]
        self.assertGreaterEqual(min(sites.count("arxiv.org"), sites.count("en.wikipedia.org")), 3)

    def test_bilingual(self):
        lesson = self.agent(language="both").run()
        self.assertRegex(to_markdown(lesson), "Ուսումնական նպատակներ")
        make_pdf(lesson, self.folder / "both.pdf")


class ModelTests(unittest.TestCase):
    def test_cut_off_answer_is_asked_again(self):
        request = httpx.Request("POST", "http://model")
        cut = httpx.Response(500, text="output that does not match the expected format", request=request)
        good = httpx.Response(200, json={"choices": [{"message": {"content": '{"a": "hi"}'}}]}, request=request)
        with mock.patch("httpx.post", side_effect=[cut, good]) as post:
            answer = LocalLLM("http://model").generate_json([], {"properties": {"a": {}}, "required": ["a"]}, max_tokens=100)
        self.assertEqual(answer, {"a": "hi"})
        self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 200)


class MailTests(Base):
    def test_addresses(self):
        self.assertTrue(mailer.is_address("name_surname@edu.aua.am"))
        for bad in ("", "name", "name@aua", "a b@c.com", "a@b.com, c@d.com"):
            self.assertFalse(mailer.is_address(bad), bad)
        with self.assertRaises(mailer.MailError):
            mailer.send("", "s", "b")

    def test_missing_password_is_explained(self):
        with mock.patch.multiple(config, EMAIL_DRY_RUN=False, SMTP_USER="", SMTP_PASSWORD=""):
            with self.assertRaisesRegex(mailer.MailError, "not set up"):
                mailer.send("a@b.com", "s", "b")


class ChatTests(Base, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ids = itertools.count(1)
        self.telegram = FakeTelegram({"good": self.pdf.read_bytes(), "bad": b"junk"})
        self.app = bot.build_app("1:TEST", self.telegram)
        await self.app.initialize()
        self.addAsyncCleanup(self.app.shutdown)

    async def _update(self, **body):
        await self.app.process_update(Update.de_json({"update_id": next(self.ids), **body}, self.app.bot))

    def _message(self, **body):
        who = {"id": 7, "is_bot": False, "first_name": "B"}
        return {"message_id": next(self.ids), "date": 1, "chat": {"id": 7, "type": "private"}, "from": who, **body}

    async def type(self, text):
        entities = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}] if text.startswith("/") else []
        await self._update(message=self._message(text=text, entities=entities))

    async def upload(self, file="good", name="deck.pdf"):
        await self._update(message=self._message(document={"file_id": file, "file_unique_id": file, "file_name": name, "file_size": 9}))

    async def tap(self, label=None, data=None):
        data = data or self.telegram.buttons()[label]
        await self._update(callback_query={"id": "1", "chat_instance": "1", "data": data, "message": self._message(text="x"),
                                           "from": {"id": 7, "is_bot": False, "first_name": "B"}})

    def outbox(self):
        return list((self.folder / "runs/outbox").glob("*.eml"))

    async def test_upload_plan_preview_send(self):
        await self.type("/start")
        await self.upload()
        await self.tap("📝 Plan a lesson")
        await self.tap("60 min")
        await self.tap("Undergraduate students")
        await self.tap("English")
        await self.type("not an email")
        self.assertIn("does not look like", self.telegram.texts()[-1])
        await self.type("teacher@aua.am")
        self.assertIn("Email preview", self.telegram.texts()[-1])
        self.assertEqual(self.outbox(), [], "nothing may be sent before the user confirms")
        send = self.telegram.buttons()["✅ Send it"]
        await self.tap(data=send)
        self.assertEqual(len(self.outbox()), 1)
        await self.tap(data=send)  # a second tap must not send twice
        self.assertEqual(len(self.outbox()), 1)
        await self.type("/status")
        self.assertIn("plan sent", self.telegram.texts()[-1])

    async def test_one_line_plan_then_revise(self):
        await self.upload()
        await self.type("/plan 45 | first-year students | en | teacher@aua.am")
        old_send = self.telegram.buttons()["✅ Send it"]
        await self.tap("✏️ Change the plan")
        await self.tap("✏️ The exercise")
        await self.type("make it easier")
        self.assertIn("Email preview", self.telegram.texts()[-1])
        await self.tap(data=old_send)  # button of the old preview
        self.assertIn("older preview", self.telegram.texts()[-1])
        self.assertEqual(self.outbox(), [])

    async def test_search_for_links_again(self):
        await self.upload()
        self.search.side_effect = web_search.SearchError("offline")
        await self.type("/plan 60 | students | en | teacher@aua.am")
        self.search.side_effect = None
        await self.tap("🔎 Search for links again")
        self.assertIn("✅ Send it", self.telegram.buttons())
        self.assertNotIn("🔎 Search for links again", self.telegram.buttons())
        self.assertTrue(any("https://site1.edu/rag" in t for t in self.telegram.texts()))

    async def test_missing_email_is_asked_before_sending(self):
        await self.upload()
        await self.type("/plan 60 | students | en")
        await self.tap("Skip, just show me the plan")
        self.assertNotIn("✅ Send it", self.telegram.buttons())
        await self.tap("✉️ Add an email address")
        await self.type("teacher@aua.am")
        await self.tap("✅ Send it")
        self.assertEqual(len(self.outbox()), 1)

    async def test_bad_file_and_wrong_order(self):
        await self.type("/plan")
        self.assertIn("First send me", self.telegram.texts()[-1])
        await self.type("/send")
        self.assertIn("no plan to send", self.telegram.texts()[-1])
        await self.upload("bad")
        self.assertIn("could not open", self.telegram.texts()[-1])
        await self.type("/status")
        self.assertIn("could not open", self.telegram.texts()[-1])

    async def test_model_is_off(self):
        await self.upload()
        with mock.patch.object(FakeLLM, "is_ready", return_value=False):
            await self.type("/plan 60 | students | en | teacher@aua.am")
        self.assertIn("not running", self.telegram.texts()[-1])

    async def test_research(self):
        await self.type("/research BM25 ranking")
        self.assertIn("https://site1.edu/rag", self.telegram.texts()[-1])


if __name__ == "__main__":
    unittest.main()
