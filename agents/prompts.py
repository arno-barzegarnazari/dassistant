"""Every prompt and the JSON shape of every answer.

Rules for writing these: one small job per prompt, short inputs, and a fixed
answer shape. A 4B model follows that much better than one giant prompt.
"""

SYSTEM = (
    "You help a university lecturer prepare a class. Use simple, precise English. "
    "Base everything on the slide text you are given. Never invent facts, numbers, papers or links. "
    "Write plain text only: no markdown, no LaTeX. Answer in JSON."
)


# ---- small helpers to describe JSON shapes -------------------------------
def text(limit):
    return {"type": "string", "minLength": 3, "maxLength": limit}


def many(item, low, high):
    return {"type": "array", "items": item, "minItems": low, "maxItems": high}


def shape(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def chat(prompt):
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]


# ---- 1. understand the lecture --------------------------------------------
UNDERSTAND = shape(
    title=text(90),
    summary=text(750),
    concepts=many(shape(name=text(60), meaning=text(240)), 4, 6),
    prerequisites=many(text(90), 2, 4),
)


def understand(outline):
    return chat(
        f"Here is a lecture. Each line starts with its slide number.\n\n{outline}\n\n"
        "Return:\n- title: the topic of the lecture\n- summary: 3 sentences on what it teaches\n"
        "- concepts: the 4 to 6 most important ideas, in lecture order, covering the start, middle and end. "
        "Each is ONE idea, not two joined by 'and'. Prefer methods that several slides explain. "
        "Name each with the same words the slides use\n"
        "- prerequisites: what students must already know (not taught in this lecture)"
    )


# ---- 2. goals ---------------------------------------------------------------
GOALS = shape(
    objectives=many(text(180), 3, 4),
    opening=text(500),
    recap=text(500),
    searches=many(text(70), 3, 3),
)


def goals(title, concepts, audience):
    return chat(
        f"Lecture: {title}\nAudience: {audience}\nMain ideas:\n{concepts}\n\nReturn:\n"
        "- objectives: 3 or 4 things students can DO after class. Start each with a verb such as "
        "explain, compare, calculate, choose\n"
        "- opening: what the teacher does in the first minutes: one concrete question or everyday situation "
        "that shows why the topic matters\n"
        "- recap: how the teacher closes: the takeaways and one exit question\n"
        "- searches: 3 web search phrases (3 to 6 words each) to find tutorials or papers on the main ideas"
    )


# ---- 3. one teaching block ----------------------------------------------------
BLOCK = shape(
    title=text(70),
    explain=text(800),
    example=text(700),
    ask=text(240),
    quote=text(300),
)


def block(title, audience, minutes, ideas, excerpts, others, extra=""):
    return chat(
        f"Lecture: {title}\nAudience: {audience}\nPlan ONE part of the class. It lasts {minutes} minutes and covers: "
        f"{ideas}\nOther parts already cover: {others or 'nothing yet'}. Do not repeat them.\n\n"
        f"Slides for this part:\n{excerpts}\n\nReturn:\n- title: short name of this part\n"
        "- explain: what the teacher explains, in order, 2 to 4 sentences. "
        "If a slide lists separate options, keep them separate and do not mix them\n"
        "- example: one complete worked example with concrete words or small numbers, including its result\n"
        "- ask: one question to check that students understood\n"
        "- quote: one sentence copied word for word from the slides above that supports this part"
        + (f"\n\nImportant: {extra}" if extra else "")
    )


# ---- 4. exercise --------------------------------------------------------------
# The questions have their own field, so the model cannot describe a situation and forget to ask anything.
EXERCISE = shape(situation=text(1500), questions=many(text(250), 2, 3), answers=many(text(400), 2, 3))


def exercise(title, audience, minutes, ideas, excerpts, extra=""):
    return chat(
        f"Lecture: {title}\nAudience: {audience}\n\nSlides:\n{excerpts}\n\n"
        f"Write ONE exercise about {ideas} that pairs of students can finish in {minutes} minutes, on paper, "
        "without a computer.\nReturn:\n- situation: under 90 words, plain sentences without a list. It must be about the lecture topic itself, for example "
        "two or three tiny made-up documents and one query, and contain ALL data the questions need\n"
        "- questions: 2 or 3 tasks about that situation. Each starts with a verb such as rank, calculate, choose, explain\n"
        "- answers: the correct answer to each question, in the same order, with the reason. "
        "Use only data from the situation"
        + (f"\n\nImportant: {extra}" if extra else "")
    )


# ---- 5. review ------------------------------------------------------------------
def review_shape(count):
    part = {"type": "integer", "minimum": 1, "maximum": count}
    return shape(problems=many(shape(part=part, fix=text(200)), 0, 2))


def review(audience, plan):
    return chat(
        f"You are a strict colleague checking a lesson plan for: {audience}\n\n{plan}\n\n"
        "List at most 2 parts with a REAL problem: an unfinished example, a wrong or unclear explanation, "
        "an exercise that asks about data it does not give, "
        "a task that does not fit its minutes, or a repeat of another part. If the plan is fine, return an empty list.\n"
        "- part: the part number\n- fix: what exactly must change"
    )


# ---- 6. choose links ---------------------------------------------------------------
def links_shape(count, want):
    pick = {"type": "integer", "minimum": 1, "maximum": count}
    return shape(picks=many(shape(result=pick, why=text(220)), want, want))


def links(title, results, want):
    return chat(
        f"Lecture: {title}\n\nSearch results:\n{results}\n\n"
        f"Choose the {want} different results that help a teacher of this lecture most. "
        "Prefer papers, university pages, documentation and good tutorials. "
        "Skip results about a side topic or another field, and very general pages.\n"
        "- result: the number of the result\n- why: one sentence on how it helps in this class, "
        "using only what its description says"
    )


# ---- 7. email -----------------------------------------------------------------------
EMAIL = shape(subject=text(110), message=text(900))


def email(title, audience, duration, objectives):
    return chat(
        f"Write a short, professional email to a lecturer. It delivers a {duration}-minute lesson plan on "
        f"'{title}' for {audience}. The goals are: {objectives}\nThe plan is attached as a PDF and a Markdown file.\n"
        "Return:\n- subject\n- message: 2 short paragraphs, friendly and clear. No greeting, no signature, "
        "no placeholders, no links"
    )


# ---- 8. translate --------------------------------------------------------------------
def translate(language, payload):
    return [
        {"role": "system", "content": f"You are a professional English to {language} translator of university "
                                      "teaching material. Keep names, formulas, acronyms and paper titles in English."},
        {"role": "user", "content": f"Translate every value of this JSON into natural {language}. "
                                    f"Keep the keys as they are and return only the JSON.\n\n{payload}"},
    ]
