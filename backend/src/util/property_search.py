import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlsplit, urlunsplit

from tavily import TavilyClient

PROPERTY_SEARCH_CANDIDATE_LIMIT = 40
PROPERTY_SEARCH_CATEGORY_PAGE_LIMIT = 3
PROPERTY_SEARCH_DIRECT_LISTING_LIMIT = 15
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
        for search_query in (query, alternate_query):
            for domains in PROPERTY_SEARCH_DOMAIN_GROUPS:
                try:
                    response = search_client.search(
                        query=search_query,
                        search_depth="advanced",
                        max_results=20,
                        country="india",
                        include_domains=domains,
                        include_domains_mode="prefer",
                        include_answer=False,
                    )
                    raw_results = (
                        response.get("results", [])
                        if isinstance(response, dict)
                        else []
                    )
                    normalized_results = _normalize_results(response)
                    successful_searches += 1
                    query_results.append(normalized_results)
                    logger.info(
                        "Property search query | raw_results=%s | valid_unique_results=%s | domain_group=%s",
                        len(raw_results) if isinstance(raw_results, list) else 0,
                        len(normalized_results),
                        ",".join(domains),
                    )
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
        result_page_count = sum(len(result_set) for result_set in query_results)
    except Exception as error:
        if isinstance(error, PropertySearchUnavailable):
            raise
        raise PropertySearchUnavailable("The property search provider is unavailable.") from error

    logger.info(
        "Property search discovery | successful_queries=%s | query_results=%s | unique_pages=%s",
        successful_searches,
        result_page_count,
        len(results),
    )
    results = _extract_listing_pages(search_client, results)
    direct_pages = discover_individual_property_pages(search_client, results)
    combined_results = _merge_results(results, direct_pages)
    logger.info(
        "Property search candidates | retrieved_pages=%s | direct_pages=%s | unique_candidates=%s",
        len(results),
        len(direct_pages),
        len(combined_results),
    )
    return combined_results


def discover_individual_property_pages(
    client: Any,
    category_results: List[Dict[str, Any]],
    category_limit: int = PROPERTY_SEARCH_CATEGORY_PAGE_LIMIT,
    listing_limit: int = PROPERTY_SEARCH_DIRECT_LISTING_LIMIT,
) -> List[Dict[str, Any]]:
    """Map a small number of portal result pages to their direct listing pages."""
    if not callable(getattr(client, "map", None)) or not callable(
        getattr(client, "extract", None)
    ):
        return []
    category_limit = max(0, min(category_limit, PROPERTY_SEARCH_CATEGORY_PAGE_LIMIT))
    listing_limit = max(0, min(listing_limit, PROPERTY_SEARCH_DIRECT_LISTING_LIMIT))
    if not category_limit or not listing_limit:
        return []

    mapped_urls = []
    seen_urls = set()
    attempted_pages = 0
    for category in category_results:
        if not _is_category_search_result(category.get("title", ""), category.get("url", "")):
            continue
        if attempted_pages >= category_limit:
            break
        attempted_pages += 1
        source_url = category["url"]
        source_host = (urlsplit(source_url).hostname or "").casefold()
        if not source_host:
            continue
        try:
            response = client.map(
                url=source_url,
                max_depth=1,
                max_breadth=20,
                limit=50,
                instructions=(
                    "Find the individual property detail pages linked from the results. "
                    "Exclude search, filter, project, and category pages."
                ),
                select_domains=[source_host],
                allow_external=False,
                timeout=20,
            )
        except Exception as error:
            logger.info(
                "Property page mapping unavailable (error=%s).",
                type(error).__name__,
            )
            continue
        raw_urls = response.get("results", []) if isinstance(response, dict) else []
        for item in raw_urls:
            mapped_url = item.get("url") if isinstance(item, dict) else item
            if not isinstance(mapped_url, str):
                continue
            try:
                parsed = urlsplit(mapped_url)
                mapped_host = (parsed.hostname or "").casefold()
            except ValueError:
                continue
            normalized_url = urlunsplit(
                (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, parsed.query, "")
            )
            if (
                parsed.scheme.lower() not in {"http", "https"}
                or parsed.username is not None
                or parsed.password is not None
                or mapped_host != source_host
                or normalized_url == source_url
                or normalized_url in seen_urls
                or _is_category_search_result("", normalized_url)
            ):
                continue
            seen_urls.add(normalized_url)
            mapped_urls.append((normalized_url, source_url, category.get("title", "")))
            if len(mapped_urls) >= listing_limit:
                break
        if len(mapped_urls) >= listing_limit:
            break

    if not mapped_urls:
        return []
    try:
        extraction = client.extract(
            urls=[item[0] for item in mapped_urls],
            extract_depth="advanced",
            query=(
                "Extract facts only for the single property on this exact listing page. "
                "Ignore recommendations and nearby listings. Preserve exact BHK, asking "
                "price, locality, area labels, and the listing title."
            ),
            chunks_per_source=5,
            timeout=20,
        )
    except Exception as error:
        logger.info(
            "Mapped property page extraction unavailable (error=%s).",
            type(error).__name__,
        )
        return []

    extracted = extraction.get("results", []) if isinstance(extraction, dict) else []
    extracted_by_url = {
        item.get("url"): item.get("raw_content", "")
        for item in extracted
        if isinstance(item, dict)
        and isinstance(item.get("url"), str)
        and isinstance(item.get("raw_content"), str)
        and item.get("raw_content", "").strip()
    }
    retrieved_at = datetime.now(timezone.utc).isoformat()
    pages = []
    for url, parent_url, parent_title in mapped_urls:
        raw_content = extracted_by_url.get(url)
        if not raw_content:
            continue
        path_title = unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])
        title = re.sub(r"[-_]+", " ", path_title)
        title = re.sub(r"\s+", " ", title).strip(" -_")[:200]
        pages.append(
            {
                "title": title or parent_title[:200],
                "url": url,
                "content": raw_content[:800],
                "raw_content": raw_content[:8000],
                "direct_extracted": True,
                "score": None,
                "retrieved_at": retrieved_at,
                "discovered_from": parent_url,
            }
        )
    logger.info(
        "Property detail page discovery | category_pages=%s | mapped_urls=%s | extracted=%s",
        attempted_pages,
        len(mapped_urls),
        len(pages),
    )
    return pages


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
    ][:PROPERTY_SEARCH_DIRECT_LISTING_LIMIT]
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
    return results


def resolve_individual_listing_urls(
    candidates: List[Dict[str, Any]],
    client: Optional[Any] = None,
    api_key: Optional[str] = None,
    limit: int = 5,
) -> Dict[str, Dict[str, str]]:
    """Resolve category-page candidate titles to same-portal individual pages."""
    if not candidates:
        return {}
    key = api_key if api_key is not None else os.getenv("TAVILY_API_KEY", "")
    if client is None and not key:
        return {}
    search_client = client if client is not None else TavilyClient(api_key=key)
    resolved: Dict[str, Dict[str, str]] = {}
    bounded_limit = max(0, min(limit, PROPERTY_SEARCH_DIRECT_LISTING_LIMIT))
    for candidate in candidates[:bounded_limit]:
        title = str(candidate.get("title") or "").strip()
        candidate_key = str(candidate.get("candidate_id") or title)
        source_url = str(candidate.get("source_url") or "").strip()
        if not title or not source_url:
            continue
        try:
            hostname = (urlsplit(source_url).hostname or "").casefold()
        except ValueError:
            continue
        portal_domain = next(
            (
                domain
                for domain in PROPERTY_SEARCH_PREFERRED_DOMAINS
                if hostname == domain or hostname.endswith(f".{domain}")
            ),
            None,
        )
        if portal_domain is None:
            continue
        query = f'"{title[:150]}" individual property listing'
        try:
            response = search_client.search(
                query=query[:400],
                search_depth="basic",
                max_results=5,
                country="india",
                include_domains=[portal_domain],
                include_answer=False,
            )
        except Exception as error:
            logger.info(
                "Individual listing URL resolution unavailable (error=%s).",
                type(error).__name__,
            )
            continue
        for result in response.get("results", []) if isinstance(response, dict) else []:
            if not isinstance(result, dict):
                continue
            result_title = result.get("title")
            url = result.get("url")
            if not isinstance(result_title, str) or not isinstance(url, str):
                continue
            try:
                parsed = urlsplit(url)
                result_host = (parsed.hostname or "").casefold()
            except ValueError:
                continue
            if (
                parsed.scheme not in {"http", "https"}
                or parsed.username is not None
                or parsed.password is not None
                or result_host != hostname
                or url == source_url
                or _is_category_search_result(result_title, url)
                or _title_match_score(title, result_title) < 0.6
            ):
                continue
            resolved[candidate_key] = {
                "url": parsed.geturl(),
                "title": result_title.strip()[:200],
                "content": (
                    result.get("content", "")[:800]
                    if isinstance(result.get("content"), str)
                    else ""
                ),
            }
            break
    logger.info(
        "Property listing URL resolution | attempted=%s | resolved=%s",
        min(len(candidates), bounded_limit),
        len(resolved),
    )
    return resolved


def _is_category_search_result(title: str, url: str) -> bool:
    combined = f"{title} {url}".casefold()
    housing_budget_route = bool(
        re.search(
            r"/in/(?:buy|rent)/[^/?#]+/"
            r"(?:houses?|homes?|flats?|apartments?|properties?)-in-[^/?#]+-"
            r"(?:under|below|above|between)-",
            url.casefold(),
        )
    )
    return bool(
        housing_budget_route
        or re.search(
            r"\b(?:houses|homes|flats|apartments|properties|listings)\s+"
            r"(?:for sale|for rent|to rent|under|below|in)\b|"
            r"\b\d+\s+(?:independent\s+)?(?:houses?|homes?|flats?|apartments?)\s+"
            r"(?:in|for sale|for rent)\b|"
            r"/(?:search|filters?|property-for-sale|property-for-rent|flats-for-sale|"
            r"independent-house-for-sale-in|independent-house-for-rent-in|"
            r"house-for-sale-in|house-for-rent-in)(?:/|\?|$)|"
            r"-(?:pppfs|ppprfs)(?:-|\?|$)",
            combined,
        )
    )


def _title_match_score(first: str, second: str) -> float:
    ignored = {
        "a", "an", "and", "apartment", "apartments", "bhk", "flat", "flats",
        "for", "house", "houses", "in", "individual", "listing", "property",
        "sale", "the", "to", "with",
    }
    first_words = {
        word for word in re.findall(r"[a-z0-9]+", first.casefold()) if word not in ignored
    }
    second_words = {
        word for word in re.findall(r"[a-z0-9]+", second.casefold()) if word not in ignored
    }
    if not first_words or not second_words:
        return 0.0
    return len(first_words & second_words) / len(first_words)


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
