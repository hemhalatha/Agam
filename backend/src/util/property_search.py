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

    search_terms = [query[:160]]
    minimum_bedrooms = criteria.get("min_bedroom")
    maximum_bedrooms = criteria.get("max_bedroom")
    if minimum_bedrooms is not None and maximum_bedrooms is not None:
        search_terms.append(f"{minimum_bedrooms} to {maximum_bedrooms} BHK")
    elif minimum_bedrooms is not None:
        search_terms.append(f"{minimum_bedrooms}+ BHK")
    elif maximum_bedrooms is not None:
        search_terms.append(f"up to {maximum_bedrooms} BHK")

    localities = criteria.get("localities") or []
    if not localities and criteria.get("locality"):
        localities = [criteria["locality"]]
    if localities:
        relation = "near" if criteria.get("location_relation") == "near" else "in"
        search_terms.append(f"{relation} {' or '.join(str(value) for value in localities)}")
    if criteria.get("city"):
        search_terms.append(str(criteria["city"]))
    if criteria.get("state"):
        search_terms.append(str(criteria["state"]))

    transaction_type = criteria.get("transaction_type")
    if transaction_type == "sale":
        search_terms.append("for sale")
    elif transaction_type == "rent":
        search_terms.append("for rent")

    for key, prefix in (("max_price", "up to"), ("min_price", "from")):
        amount = criteria.get(key)
        if amount is None:
            continue
        amount = float(amount)
        if amount >= 10_000_000:
            formatted_amount = f"₹{amount / 10_000_000:g} crore"
        elif amount >= 100_000:
            formatted_amount = f"₹{amount / 100_000:g} lakh"
        else:
            formatted_amount = f"₹{amount:,.0f}"
        search_terms.append(f"{prefix} {formatted_amount}")

    search_terms.append("individual home listing")
    return re.sub(r"\s+", " ", " ".join(search_terms)).strip()[:400]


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
