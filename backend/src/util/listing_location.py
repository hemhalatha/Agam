"""Extract location claims and their source from a property listing page."""

from __future__ import annotations

import json
import re
from html import unescape
from typing import Any
from urllib.parse import unquote, urlsplit


_LOCATION_META_KEYS = {
    "address-locality": "locality",
    "og:locality": "locality",
    "place:location:locality": "locality",
    "address-region": "state",
    "og:region": "state",
    "place:location:region": "state",
    "postal-code": "pincode",
    "og:postal_code": "pincode",
}
_LANDMARK_PATTERNS = (
    re.compile(r"\bnearby\s*:\s*([^.;\n]+)", re.IGNORECASE),
    re.compile(r"\b(?:near|behind|backside of|opposite|close to)\s+([^.;\n]+)", re.IGNORECASE),
    re.compile(r"\blandmark\s*:\s*([^.;\n]+)", re.IGNORECASE),
)
_LOCATION_PHRASE = re.compile(
    r"\b(?:located|situated|property address|address)\s*(?:at|in|:)?\s*"
    r"([A-Za-z][A-Za-z .'-]{2,80})",
    re.IGNORECASE,
)
_KNOWN_CITIES = {
    "ahmedabad", "bengaluru", "bangalore", "chennai", "delhi", "hyderabad",
    "jaipur", "kolkata", "mumbai", "pune", "surat", "visakhapatnam",
}
_KNOWN_STATES = {
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh",
    "goa", "gujarat", "haryana", "himachal pradesh", "jharkhand", "karnataka",
    "kerala", "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram",
    "nagaland", "odisha", "punjab", "rajasthan", "sikkim", "tamil nadu",
    "telangana", "tripura", "uttar pradesh", "uttarakhand", "west bengal",
}


def _clean(value: Any) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if not isinstance(value, str):
        return ""
    return " ".join(unquote(unescape(value)).split()).strip(" ,.;:-")


def _norm(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _location_from_url(url: str, criteria: dict[str, Any]) -> dict[str, str]:
    try:
        path = unquote(urlsplit(url).path).casefold()
    except ValueError:
        return {}
    parts = [part for part in path.split("/") if part]
    # NoBroker's individual listing shape uses a descriptive slug before the
    # opaque property id and /detail suffix. Ignore category/search URLs.
    slug = next(
        (
            part
            for part in reversed(parts[:-1])
            if "-in-" in part and not part.startswith(("properties-", "flats-", "houses-"))
        ),
        "",
    )
    if not slug:
        slug = next((part for part in reversed(parts) if "-in-" in part), "")
    if not slug:
        return {}
    tail = slug.rsplit("-in-", 1)[-1]
    tokens = [token for token in tail.split("-") if token]
    state = ""
    for state_name in _KNOWN_STATES:
        state_tokens = state_name.split()
        if len(tokens) > len(state_tokens) and tokens[-len(state_tokens):] == state_tokens:
            state = " ".join(tokens[-len(state_tokens):]).title()
            tokens = tokens[:-len(state_tokens)]
            break
    criteria_city = _norm(str(criteria.get("city") or ""))
    city_tokens = criteria_city.split()
    city = ""
    locality = ""
    if city_tokens and len(tokens) > len(city_tokens):
        normalized_tokens = [_norm(token) for token in tokens]
        if normalized_tokens[-len(city_tokens):] == city_tokens:
            city = str(criteria.get("city") or "").strip()
            locality_tokens = tokens[:-len(city_tokens)]
            # Avoid using a portal's search/query suffix as part of the place.
            locality = " ".join(locality_tokens).strip()
    if not locality and len(tokens) >= 2 and tokens[-1] in {"chennai", "mumbai", "delhi", "bengaluru", "hyderabad"}:
        city = tokens[-1].title()
        locality = " ".join(tokens[:-1]).strip()
    locality = re.sub(
        r"\b(?:for sale|for rent|sale|rent|apartment|apartments|flat|flats|house|houses|bhk|independent)\b",
        " ",
        locality,
        flags=re.IGNORECASE,
    )
    locality = " ".join(locality.split()).strip(" -")
    if not locality:
        return {}
    return {
        "locality": locality.title(),
        **({"city": city} if city else {}),
        **({"state": state} if state else {}),
    }


def _jsonld_addresses(page: str) -> list[dict[str, str]]:
    addresses: list[dict[str, str]] = []

    def walk(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            address = value.get("address")
            if isinstance(address, str) and address.strip():
                addresses.append({"address": _clean(address)})
            elif isinstance(address, dict):
                fields = {
                    "street": _clean(address.get("streetAddress")),
                    "locality": _clean(address.get("addressLocality")),
                    "state": _clean(address.get("addressRegion")),
                    "pincode": _clean(address.get("postalCode")),
                }
                if any(fields.values()):
                    addresses.append(fields)
            for key in ("@graph", "mainEntity", "itemListElement"):
                if key in value:
                    walk(value[key])

    for match in re.finditer(
        r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        page,
        re.IGNORECASE | re.DOTALL,
    ):
        try:
            walk(json.loads(unescape(match.group(1))))
        except (json.JSONDecodeError, TypeError):
            continue
    return addresses


def _structured_location(page: str) -> tuple[dict[str, str], str]:
    for address in _jsonld_addresses(page):
        if "locality" in address or "city" in address:
            fields = {key: address[key] for key in ("locality", "city", "state", "pincode") if address.get(key)}
            quote = ", ".join(value for value in address.values() if value)
            return fields, quote[:600]
    fields: dict[str, str] = {}
    for match in re.finditer(r"<meta\b[^>]*>", page, re.IGNORECASE):
        tag = match.group(0)
        key_match = re.search(r"(?:name|property)=[\"']([^\"']+)[\"']", tag, re.IGNORECASE)
        value_match = re.search(r"content=[\"']([^\"']+)[\"']", tag, re.IGNORECASE)
        if not key_match or not value_match:
            continue
        field = _LOCATION_META_KEYS.get(key_match.group(1).casefold())
        value = _clean(value_match.group(1))
        if field and value:
            fields[field] = value
    return fields, ", ".join(f"{key}: {value}" for key, value in fields.items())[:600]


def _source_landmarks(text: str) -> list[str]:
    landmarks: list[str] = []
    for pattern in _LANDMARK_PATTERNS:
        for match in pattern.finditer(text):
            value = _clean(match.group(1))[:160]
            if value and _norm(value) not in {_norm(item) for item in landmarks}:
                landmarks.append(value)
    return landmarks[:10]


def _explicit_page_location(
    details: dict[str, Any], evidence: dict[str, Any], result: dict[str, Any]
) -> tuple[str, str] | None:
    value = _clean(details.get("exact_location"))
    location_evidence = evidence.get("exact_location")
    quote = _clean(location_evidence.get("quote")) if isinstance(location_evidence, dict) else ""
    if not value or not quote:
        return None
    source_text = "\n".join(
        _clean(result.get(key)) for key in ("title", "content", "raw_content") if result.get(key)
    )
    # A quoted nearby/landmark clause is context, not the home's address.
    quote_contexts = [
        line
        for line in re.split(r"(?<=[.!?])\s+|[\r\n|]+", source_text)
        if _norm(quote) in _norm(line)
    ]
    if quote_contexts and all(
        re.search(
            r"\b(?:nearby|near|behind|backside of|opposite|landmark)\b",
            line,
            re.IGNORECASE,
        )
        for line in quote_contexts
    ):
        return None
    if _norm(quote) not in _norm(source_text):
        return None
    return value, quote


def _split_address(
    value: str, criteria: dict[str, Any], url_location: dict[str, str] | None = None
) -> dict[str, str]:
    parts = [_clean(part) for part in value.split(",") if _clean(part)]
    result: dict[str, str] = {}
    if not parts:
        return result
    city = _clean(criteria.get("city"))
    state = _clean(criteria.get("state"))
    if len(parts) == 1 and _norm(parts[0]) in _KNOWN_CITIES:
        return {"city": parts[0]}
    url_locality = _clean((url_location or {}).get("locality"))
    if len(parts) == 1 and url_locality and _norm(url_locality) in _norm(parts[0]):
        return {"locality": url_locality}
    if len(parts) == 1 and city and _norm(parts[0]) == _norm(city):
        return {"city": parts[0]}
    if state and _norm(parts[-1]) == _norm(state):
        result["state"] = parts.pop()
    if city and parts and _norm(parts[-1]) == _norm(city):
        result["city"] = parts.pop()
    if parts:
        result["locality"] = parts[-1]
    return result


def extract_listing_location(
    result: dict[str, Any],
    details: dict[str, Any],
    criteria: dict[str, Any],
    field_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return normalized location values, source evidence, and confidence state."""
    page_text = "\n".join(
        _clean(result.get(key))
        for key in ("title", "content", "raw_content")
        if result.get(key)
    )
    page_text = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", page_text, flags=re.IGNORECASE | re.DOTALL)
    page_text = re.sub(r"<[^>]+>", " ", page_text)
    source_url = _clean(result.get("url"))
    landmarks = _source_landmarks(page_text)
    claims: list[dict[str, str]] = []
    url_location = _location_from_url(source_url, criteria)

    explicit = _explicit_page_location(details, field_evidence or {}, result)
    if explicit:
        value, quote = explicit
        for component, component_value in _split_address(value, criteria, url_location).items():
            claims.append({
                "component": component,
                "value": component_value,
                "source_type": "listing_page",
                "source_url": source_url,
                "quote": quote,
            })

    metadata, metadata_quote = _structured_location(
        str(result.get("raw_content") or "") if result.get("direct_extracted") else ""
    )
    if metadata.get("locality") and (
        _norm(metadata["locality"]) in _KNOWN_CITIES
        or criteria.get("city")
        and _norm(metadata["locality"]) == _norm(str(criteria["city"]))
    ):
        metadata["city"] = metadata.pop("locality")
    for component, value in metadata.items():
        if component in {"locality", "city", "state", "pincode"} and value:
            claims.append({
                "component": component,
                "value": value,
                "source_type": "structured_metadata",
                "source_url": source_url,
                "quote": metadata_quote or value,
            })

    url_quote = urlsplit(source_url).path if source_url else ""
    pincode_match = re.search(r"(?<!\d)(\d{6})(?!\d)", url_quote)
    if pincode_match:
        url_location["pincode"] = pincode_match.group(1)
    for component, value in url_location.items():
        claims.append({
            "component": component,
            "value": value,
            "source_type": "url",
            "source_url": source_url,
            "quote": url_quote[:600],
        })

    # Location-language claims are lower confidence and are excluded when the
    # sentence describes a nearby landmark rather than the property itself.
    for match in _LOCATION_PHRASE.finditer(page_text):
        line_start = page_text.rfind("\n", 0, match.start()) + 1
        line_end = page_text.find("\n", match.end())
        line = page_text[line_start:line_end if line_end >= 0 else len(page_text)]
        if re.search(r"\b(?:nearby|near|behind|backside of|opposite|landmark)\b", line, re.IGNORECASE):
            continue
        location_text = _clean(match.group(1).split(".")[0])
        parts = _split_address(location_text, criteria, url_location)
        for component, value in parts.items():
            if component in {"locality", "city", "state"}:
                claims.append({
                    "component": component,
                    "value": value,
                    "source_type": "page_text",
                    "source_url": source_url,
                    "quote": line[:600],
                })

    # The user-requested city/state can classify a URL locality only when that
    # broader region occurs in the listing URL or page text. It is not itself
    # represented as listing evidence.
    normalized_source = _norm(f"{source_url} {page_text}")
    for component in ("city", "state"):
        requested = _clean(criteria.get(component))
        if requested and _norm(requested) in normalized_source and not any(
            claim["component"] == component for claim in claims
        ):
            claims.append({
                "component": component,
                "value": requested,
                "source_type": "url" if _norm(requested) in _norm(source_url) else "page_text",
                "source_url": source_url,
                "quote": source_url if _norm(requested) in _norm(source_url) else page_text[:600],
            })

    priority = {"listing_page": 0, "structured_metadata": 1, "url": 2, "page_text": 3}
    components: dict[str, str] = {}
    for component in ("locality", "city", "state", "pincode"):
        component_claims = [claim for claim in claims if claim["component"] == component]
        if not component_claims:
            continue
        component_claims.sort(key=lambda claim: priority[claim["source_type"]])
        components[component] = component_claims[0]["value"]

    conflicts: list[dict[str, str]] = []
    for component in ("locality", "city", "state", "pincode"):
        component_claims = [claim for claim in claims if claim["component"] == component]
        # Broad prose often mentions nearby or comparable localities. When a
        # listing address, structured metadata, or URL supports this component,
        # lower-priority prose must not turn that stronger claim into a conflict.
        stronger_claims = [
            claim
            for claim in component_claims
            if claim["source_type"] != "page_text"
        ]
        claims_to_compare = stronger_claims or component_claims
        values: dict[str, str] = {}
        for claim in claims_to_compare:
            values.setdefault(_norm(claim["value"]), claim["value"])
        if len(values) > 1:
            conflicts.extend(claims_to_compare)
    has_address_evidence = any(
        claim["source_type"] in {"listing_page", "structured_metadata"}
        and claim["component"] in {"locality", "city"}
        for claim in claims
    )
    if conflicts:
        status = "conflicting"
    elif has_address_evidence:
        status = "verified_address"
    elif components.get("locality"):
        status = "url_supported" if any(
            claim["component"] == "locality" and claim["source_type"] == "url"
            for claim in claims
        ) else "verified_address"
    else:
        status = "missing"

    return {
        "status": status,
        "locality": components.get("locality", ""),
        "city": components.get("city", ""),
        "state": components.get("state", ""),
        "pincode": components.get("pincode", ""),
        "landmarks": landmarks,
        "evidence": claims[:20],
    }
