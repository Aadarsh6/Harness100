from urllib.parse import quote

import httpx2


CROSSREF_URL = "https://api.crossref.org/works"


async def search_papers(
    client,
    query: str,
    limit: int = 5,
    *,
    mailto=None
):

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query is required")

    if len(query) > 300:
        raise ValueError("Search query is too long")

    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("Limit must be between 1 and 5")

    params = {
        "query": query.strip(),
        "rows": limit,
        "select": "DOI,title,issued"
    }

    if mailto:
        params["mailto"] = mailto

    try:

        response = await client.get(
            CROSSREF_URL,
            params=params
        )

    except httpx2.RequestError:

        return {
            "success": False,
            "error": "Crossref connection failed"
        }

    if response.status_code != 200:

        return {
            "success": False,
            "error": f"Crossref HTTP {response.status_code}"
        }

    try:

        items = response.json()["message"]["items"]

        if not isinstance(items, list):
            raise ValueError("Invalid items")

    except (ValueError, KeyError, TypeError):

        return {
            "success": False,
            "error": "Invalid Crossref response"
        }

    papers = []

    for item in items[:limit]:

        if not isinstance(item, dict):
            continue

        titles = item.get("title") or []
        doi = item.get("DOI")

        if not titles or not isinstance(doi, str) or not doi:
            continue

        if not isinstance(titles[0], str):
            continue

        date_parts = (
            (item.get("issued") or {}).get("date-parts")
            or []
        )

        year = (
            date_parts[0][0]
            if date_parts and date_parts[0]
            else None
        )

        papers.append({
            "title": titles[0][:500],
            "doi": doi,
            "year": year,
            "url": f"https://doi.org/{quote(doi, safe='/')}"
        })

    return {
        "success": True,
        "source": "crossref",
        "query": query.strip(),
        "count": len(papers),
        "papers": papers
    }