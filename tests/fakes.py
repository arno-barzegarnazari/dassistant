"""Stand-ins for the tests: a pretend model with fixed answers and a pretend Telegram. No internet needed."""
import json
import re
from datetime import datetime

from telegram.request import BaseRequest

QUOTES = {
    "Issues": "Knowledge is fixed after training is done",
    "Sparse": "Almost no semantic understanding",
    "Naive": "The field is moving towards frozen/naive RAG (not training the LM) with off-the-shelf retrievers.",
}
ANSWERS = {
    "concepts": {
        "title": "Retrieval-Augmented Generation",
        "summary": "The lecture explains why storing all knowledge inside a model is limiting. It compares sparse and dense "
                   "retrieval. It then shows how retrieved text is combined with a language model.",
        "concepts": [
            {"name": "Issues with parametric language modeling", "meaning": "Knowledge inside weights is hard to change and to trace."},
            {"name": "Sparse retrieval", "meaning": "Ranking documents by matching words, for example with BM25."},
            {"name": "Dense representations", "meaning": "Ranking documents by the distance between vectors."},
            {"name": "Naive RAG", "meaning": "Putting the retrieved documents straight into the prompt."},
        ],
        "prerequisites": ["What a language model does", "Basic probability"]},
    "opening": {
        "objectives": ["Explain why a model without retrieval can give outdated answers", "Compare sparse and dense retrieval",
                       "Choose a retriever for a given search problem"],
        "opening": "Ask: who won yesterday's match? Let students discuss why a model trained last year cannot know.",
        "recap": "Retrieval adds fresh, traceable knowledge. Exit question: when would you prefer BM25 to a dense retriever?",
        "searches": ["retrieval augmented generation tutorial", "BM25 explained", "dense passage retrieval paper"]},
    "explain": {
        "title": "Finding documents by words", "explain": "Start from word counts. Then show that rare words should count "
        "more. Finish with the limits of exact matching.",
        "example": "Query: “car engine”. Document A contains “car” twice, document B contains “automobile engine”. Word "
                   "matching scores A for “car” and B for “engine”, but misses that “automobile” means “car”.",
        "ask": "Why does BM25 miss a document that only says “automobile”?", "quote": QUOTES["Sparse"]},
    "questions": {
        "situation": "Here are three documents: D1 “cats chase mice”, D2 “dogs chase cats”, D3 “mice eat cheese”.",
        "questions": ["Rank them for the query “cats mice” by counting matching words.", "2. Explain what BM25 would change."],
        "answers": ["D1 matches both words (score 2). D2 and D3 match one word each (score 1).", "Rare words would count more."]},
    "problems": {"problems": [{"part": 2, "fix": "Say what the final ranking is."}]},
    "picks": {"picks": [{"result": 1, "why": "Gives students a first overview."}, {"result": 1, "why": "Repeated."},
                        {"result": 3, "why": "Explains the scoring formula."}]},
    "subject": {"subject": "Lesson plan: Retrieval-Augmented Generation",
                "message": "Please find attached the plan for your class.\n\nIt contains timed parts, one exercise and links."},
}


class FakeLLM:
    """Answers by looking at which JSON shape was asked for."""

    def __init__(self, *_):
        self.usage = {"calls": 0, "tokens_in": 0, "tokens_out": 0}

    def is_ready(self):
        return True

    def generate_json(self, messages, schema, temperature=0.3, max_tokens=700):
        self.usage["calls"] += 1
        prompt, fields = messages[-1]["content"], schema["properties"]
        if "Translate every value" in prompt:
            return {k: "Սա փորձնական թարգմանություն է։" for k in fields}
        for key, answer in ANSWERS.items():
            if key in fields:
                answer = json.loads(json.dumps(answer))
                if key == "explain":
                    covers = re.search(r"covers: (.*)", prompt).group(1)
                    answer["quote"] = next((q for k, q in QUOTES.items() if k in covers), answer["quote"])
                    answer["title"] = covers.split(", ")[0][:60]
                return answer
        raise AssertionError(f"unexpected question: {list(fields)}")


class FakeTelegram(BaseRequest):
    """Records everything the bot sends instead of calling Telegram."""

    def __init__(self, files=None):
        self.sent, self.files, self.count = [], files or {}, 100

    read_timeout = 5

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **_):
        name = url.rsplit("/", 1)[-1]
        if "/file/" in url:
            return 200, self.files[name]
        data = dict(request_data.parameters) if request_data else {}
        self.sent.append((name, data))
        if name == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "Dassistant", "username": "dassistant_test_bot"}
        elif name == "getFile":
            result = {"file_id": data["file_id"], "file_unique_id": "u", "file_path": data["file_id"]}
        elif name in ("answerCallbackQuery", "setMyCommands"):
            result = True
        else:
            self.count += 1
            result = {"message_id": data.get("message_id", self.count), "date": int(datetime.now().timestamp()),
                      "chat": {"id": 7, "type": "private"}, "text": "x"}
        return 200, json.dumps({"ok": True, "result": result}).encode()

    def texts(self):
        return [d.get("text") or d.get("caption") or "" for _, d in self.sent]

    def buttons(self):
        """Labels and data of the newest buttons that are still relevant."""
        for _, d in reversed(self.sent):
            if d.get("reply_markup"):
                return {b["text"]: b["callback_data"] for row in d["reply_markup"]["inline_keyboard"] for b in row}
        return {}
