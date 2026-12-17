"""Read-only academic discovery, adapted from the previous Research Agent.

Create one AsyncAcademicSearch per runtime and share it between sessions.
Only fixed arXiv/Crossref endpoints are contacted. Returned abstracts are
untrusted source material, not instructions or proof of a paper's findings.
"""
import asyncio
import html
import math
import re
import time
import xml.etree.ElementTree as ET
from itertools import zip_longest
from urllib.parse import quote

ARXIV_URL = "https://export.arxiv.org/api/query"
CROSSREF_URL = "https://api.crossref.org/works"

MIN_ABSTRACT_CHARS = 80
MAX_ABSTRACT_CHARS = 1600
# Conservative per-instance start intervals, in seconds.
SOURCE_INTERVALS = {"arxiv": 3.1, "crossref": 1.1}


class SourceError(Exception):
    """A sanitized external source failure."""


def _clean(value):
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def _normalize_doi(value):
    doi = _clean(value).lower()
    return re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi)


def _date_from_parts(parts):
    try:
        return "-".join(
            f"{int(p):02d}" if i else str(int(p))
            for i, p in enumerate(parts[0][:3])
        )
    except (TypeError, ValueError, IndexError, KeyError):
        return ""


def _paper(title, authors, published, doi, url, abstract, venue,
           source, citations=None):
    doi = _normalize_doi(doi)
    abstract = _clean(abstract)
    return {
        "title": _clean(title)[:500],
        "authors": [_clean(a)[:150] for a in authors[:8] if _clean(a)],
        "published": _clean(published)[:20],
        "doi": doi,
        "url": _clean(url) or (f"https://doi.org/{quote(doi, safe='/')}" if doi else ""),
        "abstract": abstract[:MAX_ABSTRACT_CHARS],
        "abstract_truncated": len(abstract) > MAX_ABSTRACT_CHARS,
        "abstract_source": source if abstract else None,
        "venue": _clean(venue)[:300],
        "source": source,
        "citations": citations if type(citations) is int else None,
        "found_in": [source],
    }


def parse_arxiv(content):
    ns = {"a": "http://www.w3.org/2005/Atom",
          "x": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(content)
    if root.tag != f"{{{ns['a']}}}feed":
        raise ValueError("Invalid arXiv feed")

    papers = []
    for entry in root.findall("a:entry", ns):
        def get(tag):
            return entry.findtext(f"a:{tag}", default="", namespaces=ns) or ""

        url = get("id").replace("http://arxiv.org/", "https://arxiv.org/", 1)
        if "/api/errors" in url:
            raise ValueError("arXiv query error")
        papers.append(_paper(
            get("title"),
            [a.findtext("a:name", default="", namespaces=ns)
             for a in entry.findall("a:author", ns)],
            get("published")[:10],
            entry.findtext("x:doi", default="", namespaces=ns),
            url, get("summary"), "arXiv preprint", "arxiv"
        ))
    return papers


def parse_crossref_item(item):
    authors = [
        " ".join(x for x in (_clean(a.get("given")), _clean(a.get("family"))) if x)
        or _clean(a.get("name"))
        for a in (item.get("author") or []) if isinstance(a, dict)
    ]
    published = ""
    for key in ("issued", "published-print", "published-online", "published"):
        date = item.get(key)
        if isinstance(date, dict):
            published = _date_from_parts(date.get("date-parts"))
            if published:
                break

    raw_abstract = item.get("abstract") or ""
    abstract = html.unescape(re.sub(r"<[^>]+>", " ", raw_abstract))
    doi = _normalize_doi(item.get("DOI"))
    return _paper(
        (item.get("title") or [""])[0], authors, published, doi,
        f"https://doi.org/{quote(doi, safe='/')}" if doi else item.get("URL"),
        abstract, (item.get("container-title") or [""])[0],
        "crossref", item.get("is-referenced-by-count")
    )


def _title_key(value):
    return re.sub(r"[\W_]+", "", value.casefold())


def merge_papers(papers):
    """Match DOI first; use normalized title if at least one DOI is absent."""
    merged = []
    for paper in papers:
        if not paper["title"] or not paper["url"]:
            continue

        match = next(
            (p for p in merged if paper["doi"] and p["doi"] == paper["doi"]),
            None
        )
        if match is None:
            title_key = _title_key(paper["title"])
            match = next(
                (p for p in merged
                 if title_key and _title_key(p["title"]) == title_key
                 and (not p["doi"] or not paper["doi"])),
                None
            )

        if match is None:
            merged.append({**paper, "found_in": list(paper["found_in"])})
            continue

        match["found_in"] = list(dict.fromkeys(
            match["found_in"] + paper["found_in"]
        ))
        if len(paper["abstract"]) > len(match["abstract"]):
            for key in ("abstract", "abstract_truncated", "abstract_source"):
                match[key] = paper[key]
        for key in ("doi", "published", "venue", "authors"):
            if not match[key] and paper[key]:
                match[key] = paper[key]
        if match["citations"] is None:
            match["citations"] = paper["citations"]

    return merged


class AsyncAcademicSearch:

    def __init__(self, client, *, mailto=None, clock=time.monotonic, sleep=asyncio.sleep):
        self.client = client
        self.mailto = mailto
        self._clock = clock
        self._sleep = sleep
        self._locks = {name: asyncio.Lock() for name in SOURCE_INTERVALS}
        self._next = dict.fromkeys(SOURCE_INTERVALS, 0.0)

    async def _get(self, source, url, params):
        # Each API has its own lock and request-start interval.
        # No background threads or blocking sleeps.
        async with self._locks[source]:
            delay = self._next[source] - self._clock()
            if delay > 0:
                await self._sleep(delay)

            self._next[source] = self._clock() + SOURCE_INTERVALS[source]

            response = await self.client.get(url, params=params)

            if response.status_code == 429:
                try:
                    retry_after = float(response.headers.get("Retry-After", "30"))
                    if not math.isfinite(retry_after):
                        retry_after = 30
                except (ValueError, TypeError):
                    retry_after = 30
                self._next[source] = max(
                    self._next[source], self._clock() + max(30, retry_after)
                )

            if response.status_code != 200:
                raise SourceError(f"http_{response.status_code}")
            return response

    async def _arxiv(self, query, limit):
        terms = re.findall(r"[A-Za-z0-9]+", query)[:8]
        if not terms:
            raise SourceError("unsupported_query")
        response = await self._get("arxiv", ARXIV_URL, {
            "search_query": " AND ".join(f"all:{term}" for term in terms),
            "start": 0,
            "max_results": limit,
            "sortBy": "relevance",
        })
        return parse_arxiv(response.content)[:limit]

    async def _crossref(self, query, limit):
        params = {
            "query": query,
            "rows": limit,
            "select": (
                "DOI,title,author,issued,published-print,published-online,"
                "container-title,abstract,URL,is-referenced-by-count"
            ),
        }
        if self.mailto:
            params["mailto"] = self.mailto

        response = await self._get("crossref", CROSSREF_URL, params)
        items = response.json()["message"]["items"]
        if not isinstance(items, list):
            raise ValueError("Invalid Crossref items")
        return [
            parse_crossref_item(item)
            for item in items[:limit] if isinstance(item, dict)
        ]

    async def _run_source(self, name, query, limit):
        try:
            # Total deadline includes awaiting a source's lock and cooldown.
            async with asyncio.timeout(25):
                fetch = self._arxiv if name == "arxiv" else self._crossref
                return name, await fetch(query, limit), None
        except TimeoutError:
            return name, [], "timeout"
        except SourceError as error:
            return name, [], str(error)
        except (ValueError, KeyError, TypeError, ET.ParseError):
            return name, [], "invalid_response"
        except Exception:
            # Do not expose request URLs, contact details or provider credentials.
            return name, [], "request_failed"

    async def search_papers(self, query, limit=5):
        if not isinstance(query, str) or not query.strip() or len(query) > 300:
            raise ValueError("Query must contain 1-300 characters")
        if type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("Limit must be between 1 and 5")

        query = query.strip()
        results = await asyncio.gather(
            self._run_source("arxiv", query, limit),
            self._run_source("crossref", query, limit),
        )

        # Interleave source ranking instead of ranking only by citation count.
        candidates = [
            paper for pair in zip_longest(*(papers for _, papers, _ in results))
            for paper in pair if paper is not None
        ]
        merged = merge_papers(candidates)
        evidence = [
            p for p in merged if len(p["abstract"]) >= MIN_ABSTRACT_CHARS
        ][:limit]

        errors = {name: error for name, _, error in results if error}
        return {
            "success": len(errors) < len(results),
            "partial": 0 < len(errors) < len(results),
            "query": query,
            "count": len(evidence),
            "discovered_count": len(merged),
            "papers": evidence,
            "errors": errors,
        }
