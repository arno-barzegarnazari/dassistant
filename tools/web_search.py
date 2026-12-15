"""Tool 2: find supporting material online.

Links only ever come from a search engine, never from the language model, and
each one is opened before it is shown. The first choice is a normal web search
(the ddgs library). If that gives too little, arXiv and Wikipedia fill the gap.

Quick check without the language model:  python -m tools.web_search "BM25 ranking"
"""
import re
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import httpx

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Dassistant/1.0"}
API_HEADERS = {"User-Agent": "Dassistant/1.0 (student project; https://core.telegram.org/bots) python-httpx"}
SKIP = ("facebook.com", "instagram.com", "tiktok.com", "pinterest.", "quora.com", "x.com", "twitter.com",
        "coursehero.com", "chegg.com", "scribd.com")


class SearchError(Exception):
    pass


def _web(query, limit):
    from ddgs import DDGS

    rows = DDGS(timeout=12).text(query, max_results=limit)
    return [{"title": r["title"], "url": r["href"], "snippet": r.get("body", "")} for r in rows]


def _wikipedia(query, limit):
    reply = httpx.get("https://en.wikipedia.org/w/api.php", headers=API_HEADERS, timeout=12, params={
        "action": "query", "list": "search", "srsearch": query, "srlimit": limit, "format": "json"})
    reply.raise_for_status()
    return [{"title": f"{r['title']} (Wikipedia)",
             "url": "https://en.wikipedia.org/wiki/" + r["title"].replace(" ", "_"),
             "snippet": re.sub(r"<[^>]+>", "", r["snippet"])} for r in reply.json()["query"]["search"]]


def _arxiv(query, limit):
    filler = {"tutorial", "explained", "introduction", "guide", "lecture", "notes", "paper", "and", "for", "the", "with", "how", "what"}
    useful = [w for w in re.findall(r"[A-Za-z0-9]{3,}", query) if w.lower() not in filler]
    terms = " AND ".join(f"all:{w}" for w in useful[:4])
    reply = httpx.get("https://export.arxiv.org/api/query", headers=API_HEADERS, timeout=20, follow_redirects=True,
                      params={"search_query": terms, "max_results": limit, "sortBy": "relevance"})
    reply.raise_for_status()
    atom = "{http://www.w3.org/2005/Atom}"
    squash = lambda text: re.sub(r"\s+", " ", text or "").strip()
    return [{"title": f"{squash(e.findtext(atom + 'title'))} (arXiv)",
             "url": squash(e.findtext(atom + "id")).replace("http://", "https://"),
             "snippet": squash(e.findtext(atom + "summary"))} for e in ET.fromstring(reply.text).iter(atom + "entry")]


def is_live(url):
    """Open the page. 403/429 mean 'exists, but blocks bots', so they count as live."""
    try:
        with httpx.stream("GET", url, headers=HEADERS, timeout=10, follow_redirects=True) as reply:
            return reply.status_code < 400 or reply.status_code in (403, 429)
    except (httpx.HTTPError, httpx.InvalidURL):
        return False


def search(queries, per_query=5, limit=10):
    """Run the queries and return live, unique results, at most five per website."""
    found, problems = [], []
    for engine in (_web, _arxiv, _wikipedia):
        if engine is _arxiv and sum(map(len, found)) >= limit:  # the normal search gave enough
            break
        for number, query in enumerate(queries):
            try:
                if engine is _arxiv and number:
                    time.sleep(3)  # arXiv asks for a pause between requests
                rows = engine(query, per_query)
                if rows:
                    found.append(rows)
            except Exception as error:  # a search engine can fail in many ways; try the next one
                problems.append(f"{engine.__name__.strip('_')}: {type(error).__name__}")
                break
    if not found:
        raise SearchError("Web search is not reachable right now (" + (", ".join(problems) or "no results") + ").")

    picked, seen, per_site = [], set(), {}
    # Take the first result of each query, then the second of each, and so on.
    for rank in range(per_query):
        for row in (rows[rank] for rows in found if rank < len(rows)):
            url, site = row["url"].split("#")[0], urlparse(row["url"]).netloc.removeprefix("www.")
            if not url.startswith("http") or url in seen or any(s in site for s in SKIP) or per_site.get(site, 0) >= 5:
                continue
            seen.add(url)
            per_site[site] = per_site.get(site, 0) + 1
            picked.append({**row, "url": url, "site": site})
    picked = picked[: limit + 4]
    with ThreadPoolExecutor(8) as pool:
        alive = list(pool.map(is_live, [r["url"] for r in picked]))
    return [row for row, ok in zip(picked, alive) if ok][:limit]


if __name__ == "__main__":  # test each engine on its own
    question = " ".join(sys.argv[1:]) or "retrieval augmented generation"
    for engine in (_web, _arxiv, _wikipedia):
        try:
            rows = engine(question, 3)
            working = sum(is_live(r["url"]) for r in rows)
            print(f"{engine.__name__.strip('_'):10} OK    {len(rows)} results, {working} links open")
        except Exception as error:
            print(f"{engine.__name__.strip('_'):10} FAIL  {type(error).__name__}: {str(error)[:150]}")
