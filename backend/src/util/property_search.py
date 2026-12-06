import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from tavily import TavilyClient

PROPERTY_SEARCH_CANDIDATE_LIMIT = 20
PROPERTY_SEARCH_PREFERRED_DOMAINS = (
    "99acres.com",
    "magicbricks.com",
    "housing.com",
    "nobroker.in",
)


class PropertySearchUnavailable(RuntimeError):
    """Raised when live property search is not configured or fails."""


def search_properties(
    user_query: str,
    criteria: Dict[str, Any],
    client: Optional[Any] = None,
    api_key: Optional[str] = None,
    allow_query_location: bool = False,
) -> List[Dict[str, Any]]:
    if (
        not criteria.get("city")
        and not criteria.get("state")
        and not criteria.get("locality")
        and not criteria.get("localities")
        and not allow_query_location
    ):
        raise ValueError("A city or region is required to search for property listings.")

    key = api_key if api_key is not None else os.getenv("TAVILY_API_KEY", "")
    if not key and client is None:
        raise PropertySearchUnavailable("TAVILY_API_KEY is not configured.")

    query = _build_search_query(user_query, criteria)
    try:
        search_client = client if client is not None else TavilyClient(api_key=key)
        response = search_client.search(
            query=query,
            search_depth="advanced",
            max_results=PROPERTY_SEARCH_CANDIDATE_LIMIT,
            country="india",
            include_domains=PROPERTY_SEARCH_PREFERRED_DOMAINS,
            include_domains_mode="prefer",
            include_answer=False,
            include_raw_content="markdown",
        )
    except Exception as error:
        raise PropertySearchUnavailable("The property search provider is unavailable.") from error

    return _normalize_results(response)


def _build_search_query(user_query: str, criteria: Dict[str, Any]) -> str:
    query = re.sub(r"\s+", " ", user_query).strip()
    if not query:
        raise ValueError("A property search query is required.")

    details = []
    for key, label in (
        ("locality", "locality or neighborhood"),
        ("localities", "localities"),
        ("location_relation", "location relation"),
        ("city", "city"),
        ("state", "state or region"),
        ("transaction_type", "transaction type"),
        ("min_bedroom", "minimum bedrooms"),
        ("max_bedroom", "maximum bedrooms"),
        ("min_bathroom", "minimum bathrooms"),
        ("min_price", "minimum price"),
        ("max_price", "maximum price"),
    ):
        if key == "locality" and criteria.get("localities"):
            continue
        value = criteria.get(key)
        if isinstance(value, list):
            value = ", ".join(str(item).strip() for item in value if str(item).strip())
        if value is not None and str(value).strip():
            details.append(f"{label} {str(value).strip()}")

    search_query = f"{query[:250]} property home real estate listings"
    if details:
        search_query += " " + " ".join(details)
    return search_query[:400]


def _normalize_results(response: Dict[str, Any]) -> List[Dict[str, Any]]:
    results = response.get("results", [])
    if not isinstance(results, list):
        return []

    normalized = []
    seen_urls = set()
    retrieved_at = datetime.now(timezone.utc).isoformat()
    for result in results:
        if not isinstance(result, dict):
            continue
        title = result.get("title")
        url = result.get("url")
        content = result.get("content")
        if not all(isinstance(value, str) and value.strip() for value in (title, url)):
            continue
        parsed_url = urlsplit(url.strip())
        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.netloc
            or parsed_url.username is not None
            or parsed_url.password is not None
        ):
            continue
        normalized_url = parsed_url.geturl()
        if normalized_url in seen_urls:
            continue
        seen_urls.add(normalized_url)
        normalized.append(
            {
                "title": title.strip()[:200],
                "url": normalized_url,
                "content": content.strip()[:800] if isinstance(content, str) else "",
                "raw_content": (
                    result.get("raw_content", "")[:8000]
                    if isinstance(result.get("raw_content"), str)
                    else ""
                ),
                "score": result.get("score"),
                "retrieved_at": retrieved_at,
            }
        )
        if len(normalized) == PROPERTY_SEARCH_CANDIDATE_LIMIT:
            break
    return normalized
