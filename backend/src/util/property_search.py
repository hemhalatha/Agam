import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlsplit

from tavily import TavilyClient

PROPERTY_SEARCH_CANDIDATE_LIMIT = 20
PROPERTY_SEARCH_PREFERRED_DOMAINS = (
    "99acres.com",
    "magicbricks.com",
    "housing.com",
    "nobroker.in",
)
PROPERTY_SEARCH_DOMAIN_GROUPS = (
    PROPERTY_SEARCH_PREFERRED_DOMAINS[:2],
    PROPERTY_SEARCH_PREFERRED_DOMAINS[2:],
)
_EXPLICIT_BEDROOM_QUERY = re.compile(
    r"\b\d{1,2}\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?(?:bhk|bedrooms?)\b",
    re.IGNORECASE,
)
_CATEGORY_PAGE_TITLE = re.compile(
    r"\b(?:(?:resale|second[-\s]+hands?)\s+)?"
    r"(?:flats|apartments|houses|homes|properties|listings)\b.*"
    r"\b(?:for sale|for rent|sale|rent|below|under)\b",
    re.IGNORECASE,
)
_CATEGORY_PAGE_PATH = re.compile(
    r"/(?:properties|property|flats|apartments|houses|homes|resale-flats|"
    r"second-hand-flats)-(?:for-sale|for-rent|in|under|below)(?:[-_/]|$)|"
    r"/(?:buy-property-in|search/(?:property|flat|house)/(?:buy|rent))(?:[-_/]|$)",
    re.IGNORECASE,
)
_MAX_CATEGORY_PAGES_TO_MAP = 2
_MAX_DISCOVERED_LISTING_URLS = 10
logger = logging.getLogger(__name__)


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
    alternate_query = _build_alternate_search_query(user_query, criteria)
    try:
        search_client = client if client is not None else TavilyClient(api_key=key)
        query_results = []
        successful_searches = 0
        for search_query, domains in zip(
            (query, alternate_query), PROPERTY_SEARCH_DOMAIN_GROUPS
        ):
            try:
                response = search_client.search(
                    query=search_query,
                    search_depth="advanced",
                    max_results=10,
                    country="india",
                    include_domains=domains,
                    include_domains_mode="prefer",
                    include_answer=False,
                )
                successful_searches += 1
                query_results.append(_normalize_results(response))
            except Exception as error:
                logger.warning(
                    "Property search failed for a domain group; keeping other results (error=%s).",
                    type(error).__name__,
                )
        if successful_searches == 0:
            raise PropertySearchUnavailable(
                "The property search provider is unavailable."
            )
        results = _merge_results(*query_results)
    except Exception as error:
        if isinstance(error, PropertySearchUnavailable):
            raise
        raise PropertySearchUnavailable("The property search provider is unavailable.") from error

    results = _discover_individual_listing_pages(search_client, results)
    return _extract_listing_pages(search_client, results)


def _preferred_domain_for_url(url: str) -> str | None:
    try:
        hostname = (urlsplit(url).hostname or "").casefold()
    except ValueError:
        return None
    return next(
        (
            domain
            for domain in PROPERTY_SEARCH_PREFERRED_DOMAINS
            if hostname == domain or hostname.endswith(f".{domain}")
        ),
        None,
    )


def _is_category_page(result: Dict[str, Any]) -> bool:
    if _CATEGORY_PAGE_TITLE.search(str(result.get("title", ""))):
        return True
    try:
        path = urlsplit(str(result.get("url", ""))).path
    except ValueError:
        return False
    return bool(_CATEGORY_PAGE_PATH.search(path))


def _candidate_title_from_url(url: str) -> str:
    try:
        slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    except ValueError:
        slug = "Property listing"
    return re.sub(r"[-_]+", " ", unquote(slug)).strip()[:200] or "Property listing"


def _discover_individual_listing_pages(
    client: Any, results: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Use search/category pages to discover detail URLs, never as home cards."""
    direct_results = [result for result in results if not _is_category_page(result)]
    category_results = [result for result in results if _is_category_page(result)]
    if not category_results or not hasattr(client, "map"):
        return direct_results[:PROPERTY_SEARCH_CANDIDATE_LIMIT]

    category_sources = []
    mapped_domains = set()
    for source in category_results:
        domain = _preferred_domain_for_url(source["url"])
        if not domain or domain in mapped_domains:
            continue
        category_sources.append(source)
        mapped_domains.add(domain)
        if len(category_sources) >= _MAX_CATEGORY_PAGES_TO_MAP:
            break

    discovered = []
    mapped_source_pages = 0
    seen_urls = {result["url"] for result in direct_results}
    for source in category_sources:
        domain = _preferred_domain_for_url(source["url"])
        if not domain:
            continue
        try:
            response = client.map(
                url=source["url"],
                max_depth=1,
                max_breadth=20,
                limit=10,
                instructions=(
                    "Find individual residential property detail pages linked from this "
                    "page. Exclude search, filter, category, project overview, and "
                    "recommendation pages."
                ),
                select_domains=[domain],
                allow_external=False,
                timeout=15,
            )
            mapped_source_pages += 1
        except Exception as error:
            logger.warning(
                "Property listing link discovery failed; continuing with other pages (error=%s).",
                type(error).__name__,
            )
            continue

        mapped_urls = response.get("results", []) if isinstance(response, dict) else []
        if not isinstance(mapped_urls, list):
            continue
        for item in mapped_urls:
            candidate_url = item.get("url") if isinstance(item, dict) else item
            if not isinstance(candidate_url, str):
                continue
            try:
                parsed = urlsplit(candidate_url.strip())
            except ValueError:
                continue
            normalized_url = parsed.geturl()
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.username is not None
                or parsed.password is not None
                or _preferred_domain_for_url(normalized_url) != domain
                or _CATEGORY_PAGE_PATH.search(parsed.path)
                or normalized_url in seen_urls
            ):
                continue
            seen_urls.add(normalized_url)
            discovered.append(
                {
                    "title": _candidate_title_from_url(normalized_url),
                    "url": normalized_url,
                    "content": "",
                    "raw_content": "",
                    "direct_extracted": False,
                    "score": source.get("score"),
                    "retrieved_at": source.get("retrieved_at"),
                    "discovered_from": source["url"],
                }
            )
            if len(discovered) >= _MAX_DISCOVERED_LISTING_URLS:
                break
        if len(discovered) >= _MAX_DISCOVERED_LISTING_URLS:
            break

    if category_results and not discovered:
        logger.info(
            "Category pages found but no individual listing URLs were discovered | pages=%s",
            mapped_source_pages,
        )
    logger.info(
        "Property listing discovery | category_pages=%s | mapped_pages=%s | individual_urls=%s | direct_pages=%s",
        len(category_results),
        mapped_source_pages,
        len(discovered),
        len(direct_results),
    )
    return _merge_results(
        direct_results,
        discovered,
    )[:PROPERTY_SEARCH_CANDIDATE_LIMIT]


def _alternate_location_terms(criteria: Dict[str, Any]) -> List[str]:
    locations = criteria.get("localities") or []
    if not locations and criteria.get("locality"):
        locations = [criteria["locality"]]
    return [str(location).strip() for location in locations if str(location).strip()]


def _build_alternate_search_query(user_query: str, criteria: Dict[str, Any]) -> str:
    """Search alternate portals with the user's wording and listing synonyms."""
    terms = [user_query.strip()[:220]] if user_query.strip() else []
    minimum_bedrooms = criteria.get("min_bedroom")
    maximum_bedrooms = criteria.get("max_bedroom")
    if not _EXPLICIT_BEDROOM_QUERY.search(user_query):
        if minimum_bedrooms is not None and maximum_bedrooms is not None:
            terms.append(f"{minimum_bedrooms} to {maximum_bedrooms} BHK")
        elif minimum_bedrooms is not None:
            terms.append(f"{minimum_bedrooms}+ BHK")
        elif maximum_bedrooms is not None:
            terms.append(f"up to {maximum_bedrooms} BHK")

    query_text = user_query.casefold()
    if "villa" in query_text:
        terms.append("villa")
    elif "apartment" in query_text or "flat" in query_text:
        terms.append("flat apartment")
    else:
        terms.append("independent house home")

    transaction = criteria.get("transaction_type")
    if transaction == "sale":
        terms.append("sale resale")
    elif transaction == "rent":
        terms.append("rent lease")

    locations = _alternate_location_terms(criteria)
    if locations:
        relation = "near" if criteria.get("location_relation") == "near" else "in"
        terms.append(f"{relation} " + " or ".join(locations))
    for key in ("city", "state"):
        if criteria.get(key):
            terms.append(str(criteria[key]))
    terms.append("individual property listing")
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
        terms.append(f"{prefix} {formatted_amount}")
    return re.sub(r"\s+", " ", " ".join(terms)).strip()[:400]


def _merge_results(
    *result_sets: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    merged = []
    seen_urls = set()
    maximum_length = max((len(results) for results in result_sets), default=0)
    for index in range(maximum_length):
        for results in result_sets:
            if index >= len(results):
                continue
            result = results[index]
            url = result["url"]
            if url in seen_urls:
                continue
            seen_urls.add(url)
            merged.append(result)
            if len(merged) >= PROPERTY_SEARCH_CANDIDATE_LIMIT:
                return merged
    return merged


def _is_preferred_listing_url(url: str) -> bool:
    try:
        hostname = (urlsplit(url).hostname or "").casefold()
    except ValueError:
        return False
    return any(
        hostname == domain or hostname.endswith(f".{domain}")
        for domain in PROPERTY_SEARCH_PREFERRED_DOMAINS
    )


def _extract_listing_pages(
    client: Any, results: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    urls = [
        result["url"]
        for result in results
        if _is_preferred_listing_url(result["url"])
    ][:10]
    if not urls or not hasattr(client, "extract"):
        return results

    extraction_query = (
        "For the single property on this exact page, extract its asking price, exact "
        "locality, BHK, and area measurements. Keep carpet, built-up, super built-up, "
        "and plot areas separate and preserve their labels. Ignore similar or "
        "recommended properties."
    )
    try:
        response = client.extract(
            urls=urls,
            extract_depth="advanced",
            query=extraction_query,
            chunks_per_source=5,
            timeout=15,
        )
    except Exception as error:
        logger.warning(
            "Direct listing extraction unavailable; using search snippets (error=%s).",
            type(error).__name__,
        )
        return results

    extraction_results = response.get("results", []) if isinstance(response, dict) else []
    extracted_by_url = {
        item.get("url"): item.get("raw_content", "")
        for item in extraction_results
        if isinstance(item, dict)
        and isinstance(item.get("url"), str)
        and isinstance(item.get("raw_content"), str)
        and item.get("raw_content", "").strip()
    }
    logger.info(
        "Direct property page extraction | attempted=%s | extracted=%s",
        len(urls),
        len(extracted_by_url),
    )
    for result in results:
        extracted_text = extracted_by_url.get(result["url"])
        if extracted_text:
            result["raw_content"] = extracted_text[:8000]
            result["direct_extracted"] = True
            if result.get("discovered_from"):
                result["title"] = _title_from_extracted_content(extracted_text) or result[
                    "title"
                ]
    return results


def _title_from_extracted_content(content: str) -> str:
    for line in content.splitlines():
        match = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match:
            title = match.group(1).strip()
            if title:
                return title[:200]
    return ""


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
                "direct_extracted": False,
                "score": result.get("score"),
                "retrieved_at": retrieved_at,
            }
        )
        if len(normalized) == PROPERTY_SEARCH_CANDIDATE_LIMIT:
            break
    return normalized
