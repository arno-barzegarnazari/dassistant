"""The lesson package: how minutes are split, and how it is written as Markdown."""

LABELS = {
    "en": dict(audience="Audience", duration="Duration", min="min", summary="Summary", concepts="Concept map",
               before="Students should already know", goals="Learning objectives", plan="Timed plan", example="Example",
               ask="Ask", slides="Slides", exercise="Exercise", solution="Solution", links="Useful links",
               proof="Where the claims come from", opening="Opening", recap="Recap", practice="Practice in pairs",
               brk="Break", rest="Short break.", slide="slide", web="web", found="found on the slide",
               missing="not found in the slides: check it"),
    "hy": dict(audience="Լսարան", duration="Տևողություն", min="րոպե", summary="Ամփոփում", concepts="Հասկացությունների քարտեզ",
               before="Ուսանողները պետք է արդեն իմանան", goals="Ուսումնական նպատակներ", plan="Դասի ժամանակացույց",
               example="Օրինակ", ask="Հարց", slides="Սլայդներ", exercise="Վարժություն", solution="Լուծում",
               links="Օգտակար հղումներ", proof="Պնդումների աղբյուրները", opening="Սկիզբ", recap="Ամփոփում",
               practice="Աշխատանք զույգերով", brk="Ընդմիջում", rest="Կարճ ընդմիջում։", slide="սլայդ", web="կայք",
               found="գտնվել է սլայդում", missing="սլայդներում չի գտնվել․ ստուգեք"),
}
ICONS = {"opening": "🔔", "teach": "📘", "practice": "✏️", "break": "☕", "recap": "🎯"}


def schedule(total):
    """Split the minutes with plain arithmetic, so the plan always adds up.

    Returns [(kind, minutes), ...]. Roughly: 8% opening, 22% practice, 8% recap,
    a 5-minute break for long classes, and the rest is teaching in parts of about 12 minutes.
    """
    opening = recap = max(2, round(total * 0.08))
    practice = max(4, round(total * 0.22))
    pause = 5 if total >= 80 else 0
    teaching = total - opening - recap - practice - pause
    count = max(1, min(4, round(teaching / 12)))
    parts = [teaching // count + (1 if i < teaching % count else 0) for i in range(count)]
    plan = [("opening", opening)] + [("teach", m) for m in parts]
    if pause:
        plan.insert(1 + (count + 1) // 2, ("break", pause))
    plan.append(("practice", practice))  # students practise after seeing all the ideas
    return plan + [("recap", recap)]


def slide_refs(numbers):
    return ", ".join(f"S{n}" for n in sorted(numbers))


def to_markdown(p):
    """The full document. It is built from the same data as the PDF, so both always match."""
    t = LABELS["hy" if p["language"] == "hy" else "en"]
    out = [f"# {p['title']}", "",
           f"**{t['audience']}:** {p['audience']}  ", f"**{t['duration']}:** {p['duration']} {t['min']}  ",
           f"**{t['slides']}:** {p['deck']}", "",
           f"## {t['summary']}", p["summary"], "", f"## {t['concepts']}"]
    out += [f"- **{c['name']}**: {c['meaning']} [{slide_refs(c['slides'])}]" for c in p["concepts"]]
    out += ["", f"**{t['before']}:** " + "; ".join(p["prerequisites"]), "", f"## {t['goals']}"]
    out += [f"{i}. {g}" for i, g in enumerate(p["objectives"], 1)]
    out += ["", f"## {t['plan']}"]
    for b in p["blocks"]:
        refs = f" [{slide_refs(b['slides'])}]" if b["slides"] else ""
        out += ["", f"### {b['start']}–{b['end']} {t['min']} · {b['title']}{refs}", b["explain"]]
        if b.get("example"):
            out += ["", f"**{t['example']}:** {b['example']}", "", f"**{t['ask']}:** {b['ask']}"]
    out += ["", f"## {t['exercise']}", p["exercise"]["task"].replace("\n", "  \n"), "",
            f"**{t['solution']}:**  ", p["exercise"]["solution"].replace("\n", "  \n"),
            "", f"## {t['links']}"]
    out += [f"- [{l['title']}]({l['url']}): {l['why']}" for l in p["links"]] or ["- –"]
    out += ["", f"## {t['proof']}"]
    out += [f"- {'✓' if e['ok'] else '?'} “{e['claim']}” ({e['source']}; {t['found'] if e['ok'] else t['missing']})"
            for e in p["evidence"] if e["kind"] == "slide"]
    out += [f"- ✓ {e['claim']} ({e['source']})" for e in p["evidence"] if e["kind"] == "web"]
    if p.get("notes"):
        out += ["", "---", *[f"_{n}_  " for n in p["notes"]]]
    if p.get("armenian"):
        out += ["", "---", "", to_markdown(p["armenian"])]
    return "\n".join(out)
