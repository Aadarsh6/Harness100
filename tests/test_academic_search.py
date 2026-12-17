import asyncio
import unittest
from unittest.mock import AsyncMock

from tools.academic_search import (
    AsyncAcademicSearch, ARXIV_URL, CROSSREF_URL, SourceError,
    parse_arxiv, parse_crossref_item, merge_papers,
)

ABSTRACT = "A synthetic research abstract describing a study, its method, and the observed results. " * 3
ATOM = f"""<feed xmlns="http://www.w3.org/2005/Atom"
  xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <title>Agent systems</title><id>http://arxiv.org/abs/1234.5678</id>
    <author><name>Test Author</name></author>
    <published>2024-01-02T00:00:00Z</published>
    <summary>{ABSTRACT}</summary><arxiv:doi>10.1234/test</arxiv:doi>
  </entry></feed>""".encode()


def item(doi="10.1234/test", title="Agent systems", abstract=ABSTRACT):
    return {"DOI": doi, "title": [title], "abstract": f"<jats:p>{abstract}</jats:p>",
            "author": [{"given": "Test", "family": "Author"}],
            "issued": {"date-parts": [[2024, 1, 2]]},
            "is-referenced-by-count": 4}


class Response:
    def __init__(self, status=200, *, content=b"", data=None, headers=None):
        self.status_code = status
        self.content = content
        self.data = data
        self.headers = headers or {}

    def json(self):
        return self.data


def client_for(arxiv=None, crossref=None):
    async def get(url, params):
        return {
            ARXIV_URL: arxiv or Response(content=ATOM),
            CROSSREF_URL: crossref or Response(data={"message": {"items": [item()]}}),
        }[url]
    client = AsyncMock()
    client.get.side_effect = get
    return client


class ParserTests(unittest.TestCase):
    def test_arxiv_normalization(self):
        paper = parse_arxiv(ATOM)[0]
        self.assertEqual(paper["doi"], "10.1234/test")
        self.assertEqual(paper["venue"], "arXiv preprint")
        self.assertEqual(paper["url"], "https://arxiv.org/abs/1234.5678")

    def test_crossref_metadata(self):
        paper = parse_crossref_item(item(doi="HTTPS://DOI.ORG/10.1234/TEST"))
        self.assertEqual(paper["doi"], "10.1234/test")
        self.assertEqual(paper["published"], "2024-01-02")
        self.assertEqual(paper["authors"], ["Test Author"])
        self.assertNotIn("<jats:p>", paper["abstract"])

    def test_dedup_by_doi(self):
        papers = merge_papers([parse_arxiv(ATOM)[0], parse_crossref_item(item())])
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]["found_in"], ["arxiv", "crossref"])
        self.assertEqual(papers[0]["citations"], 4)

    def test_dedup_by_title_with_missing_doi(self):
        a = parse_arxiv(ATOM)[0]
        a["doi"] = ""
        papers = merge_papers([a, parse_crossref_item(item())])
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]["doi"], "10.1234/test")

    def test_different_dois_not_merged(self):
        a = parse_crossref_item(item(doi="10.1234/a"))
        b = parse_crossref_item(item(doi="10.1234/b"))
        self.assertEqual(len(merge_papers([a, b])), 2)


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_multi_source_search(self):
        client = client_for()
        result = await AsyncAcademicSearch(client).search_papers("agent systems")
        self.assertTrue(result["success"])
        self.assertEqual(result["count"], 1)
        self.assertFalse(result["partial"])
        self.assertEqual(client.get.await_count, 2)

    async def test_partial_failure(self):
        client = client_for(arxiv=Response(503))
        result = await AsyncAcademicSearch(client).search_papers("agent systems")
        self.assertTrue(result["success"])
        self.assertTrue(result["partial"])
        self.assertEqual(result["errors"], {"arxiv": "http_503"})
        self.assertEqual(result["count"], 1)

    async def test_all_sources_fail(self):
        client = client_for(arxiv=Response(503), crossref=Response(429))
        result = await AsyncAcademicSearch(client).search_papers("agent systems")
        self.assertFalse(result["success"])
        self.assertFalse(result["partial"])
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["errors"]["crossref"], "http_429")

    async def test_title_only_is_not_evidence(self):
        feed = b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        client = client_for(arxiv=Response(content=feed), crossref=Response(
            data={"message": {"items": [item(abstract="")]}}
        ))
        result = await AsyncAcademicSearch(client).search_papers("agent systems")
        self.assertTrue(result["success"])
        self.assertEqual(result["discovered_count"], 1)
        self.assertEqual(result["count"], 0)

    async def test_invalid_arguments_do_not_call_network(self):
        client = client_for()
        search = AsyncAcademicSearch(client)
        for query, limit in [("", 5), ("agents", 6), ("agents", True)]:
            with self.assertRaises(ValueError):
                await search.search_papers(query, limit)
        client.get.assert_not_awaited()

    async def test_source_rate_spacing_and_serialization(self):
        now = 100.0
        starts = []
        active = 0
        peak = 0

        async def sleep(delay):
            nonlocal now
            now += delay

        async def get(url, params):
            nonlocal active, peak
            starts.append(now)
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0)
            active -= 1
            return Response(content=ATOM)

        client = AsyncMock()
        client.get.side_effect = get
        search = AsyncAcademicSearch(client, clock=lambda: now, sleep=sleep)
        await asyncio.gather(*[
            search._get("arxiv", ARXIV_URL, {}) for _ in range(3)
        ])
        self.assertEqual(peak, 1)
        self.assertAlmostEqual(starts[1] - starts[0], 3.1)
        self.assertAlmostEqual(starts[2] - starts[1], 3.1)

    async def test_429_backoff_before_next_source_request(self):
        now = 100.0
        waits = []

        async def sleep(delay):
            nonlocal now
            waits.append(delay)
            now += delay

        client = AsyncMock()
        client.get.side_effect = [
            Response(429, headers={"Retry-After": "40"}),
            Response(),
        ]
        search = AsyncAcademicSearch(client, clock=lambda: now, sleep=sleep)
        with self.assertRaisesRegex(SourceError, "http_429"):
            await search._get("crossref", CROSSREF_URL, {})
        await search._get("crossref", CROSSREF_URL, {})
        self.assertEqual(waits, [40.0])

    async def test_cancellation_propagates(self):
        started = asyncio.Event()
        async def blocked(url, params):
            started.set()
            await asyncio.Event().wait()
        client = AsyncMock()
        client.get.side_effect = blocked
        task = asyncio.create_task(AsyncAcademicSearch(client).search_papers("agents"))
        await asyncio.wait_for(started.wait(), timeout=1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task


if __name__ == "__main__":
    unittest.main()
