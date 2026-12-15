"""Locality geocoding with Nominatim policy safeguards.

Only public locality, city, and state names are sent to the geocoder. Calls use
the shared PostgreSQL advisory lock so separate workers using the same database
cannot exceed one request per second. If that shared limiter is unavailable,
geocoding fails closed and callers can retain the candidate as unverified.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator
from urllib.parse import urlsplit

import requests
from sqlalchemy import text

logger = logging.getLogger(__name__)

DEFAULT_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
DEFAULT_USER_AGENT = "AgamPropertySearch/1.0"
DEFAULT_ATTRIBUTION = "© OpenStreetMap contributors"
DEFAULT_NEAR_RADIUS_KM = 5.0
_CACHE_TTL_SECONDS = 30 * 24 * 60 * 60
_NEGATIVE_CACHE_TTL_SECONDS = 30 * 60
_TRANSIENT_ERROR_CACHE_TTL_SECONDS = 30
_CACHE_MAX_ENTRIES = 2048
_ADVISORY_LOCK_KEY = 0x4147414D4E4F4D49
_cache: dict[str, tuple[float, GeoPoint | None]] = {}
_cache_lock = threading.Lock()


@dataclass(frozen=True)
class GeoPoint:
    latitude: float
    longitude: float
    display_name: str


def near_radius_km() -> float:
    raw_value = os.getenv("PROPERTY_SEARCH_NEAR_RADIUS_KM", "").strip()
    if not raw_value:
        return DEFAULT_NEAR_RADIUS_KM
    try:
        value = float(raw_value)
    except ValueError:
        logger.warning("Invalid PROPERTY_SEARCH_NEAR_RADIUS_KM; using 5 km.")
        return DEFAULT_NEAR_RADIUS_KM
    if not math.isfinite(value) or not 0 < value <= 100:
        logger.warning("Invalid PROPERTY_SEARCH_NEAR_RADIUS_KM; using 5 km.")
        return DEFAULT_NEAR_RADIUS_KM
    return value


def geocoder_attribution() -> str:
    return os.getenv("GEOCODING_ATTRIBUTION", DEFAULT_ATTRIBUTION).strip()[:200]


def _geocoder_config() -> tuple[str, str] | None:
    if os.getenv("GEOCODING_ENABLED", "true").strip().casefold() in {
        "0", "false", "no", "off"
    }:
        return None

    endpoint = os.getenv("GEOCODING_BASE_URL", DEFAULT_NOMINATIM_URL).strip()
    user_agent = os.getenv("GEOCODING_USER_AGENT", DEFAULT_USER_AGENT).strip()
    try:
        parsed = urlsplit(endpoint)
    except ValueError:
        return None
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or not user_agent
    ):
        logger.warning("Geocoding endpoint or application User-Agent is invalid.")
        return None
    return endpoint, user_agent


def _cache_key(locality: str, city: str | None, state: str | None) -> str:
    return ", ".join(
        part.strip().casefold()
        for part in (locality, city or "", state or "")
        if part.strip()
    )


def _cached_point(key: str) -> tuple[bool, GeoPoint | None]:
    now = time.monotonic()
    with _cache_lock:
        item = _cache.get(key)
        if item is None:
            return False, None
        expires_at, point = item
        if expires_at <= now:
            _cache.pop(key, None)
            return False, None
        return True, point


def _remember(key: str, point: GeoPoint | None) -> None:
    ttl = _CACHE_TTL_SECONDS if point is not None else _NEGATIVE_CACHE_TTL_SECONDS
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX_ENTRIES:
            oldest_key = min(_cache, key=lambda cached_key: _cache[cached_key][0])
            _cache.pop(oldest_key, None)
        _cache[key] = (time.monotonic() + ttl, point)


def _remember_transient_error(key: str) -> None:
    """Briefly cache failures to avoid repeating a timed-out lookup per candidate."""
    with _cache_lock:
        _cache[key] = (
            time.monotonic() + _TRANSIENT_ERROR_CACHE_TTL_SECONDS,
            None,
        )


@contextmanager
def _nominatim_request_slot() -> Iterator[None]:
    """Serialize requests across workers sharing the configured PostgreSQL DB."""
    from src.db import get_engine

    connection = get_engine().connect()
    locked = False
    try:
        connection.execute(
            text("SELECT pg_advisory_lock(:lock_key)"),
            {"lock_key": _ADVISORY_LOCK_KEY},
        )
        connection.commit()
        locked = True
        try:
            yield
        finally:
            # Waiting after the response is intentionally conservative: even
            # very fast responses are separated by at least one full second.
            time.sleep(1.0)
    finally:
        if locked:
            try:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": _ADVISORY_LOCK_KEY},
                )
                connection.commit()
            except Exception:
                # Closing a pooled connection without releasing a session lock
                # could strand the limiter, so force PostgreSQL to drop it.
                connection.invalidate()
                logger.warning("Could not release the shared Nominatim request lock.")
            finally:
                connection.close()
        else:
            connection.close()


def geocode_locality(
    locality: str, city: str | None = None, state: str | None = None
) -> GeoPoint | None:
    """Resolve a locality, returning ``None`` if disabled or not verifiable."""
    clean_locality = locality.strip()
    if not clean_locality:
        return None
    config = _geocoder_config()
    if config is None:
        return None

    key = _cache_key(clean_locality, city, state)
    found, cached = _cached_point(key)
    if found:
        return cached

    endpoint, user_agent = config
    query = ", ".join(
        value.strip()
        for value in (clean_locality, city or "", state or "")
        if value.strip()
    )
    try:
        with _nominatim_request_slot():
            response = requests.get(
                endpoint,
                params={"q": query, "format": "jsonv2", "limit": 1},
                headers={"User-Agent": user_agent},
                timeout=8,
            )
            response.raise_for_status()
            results = response.json()
        point = _parse_point(results)
    except Exception as error:
        _remember_transient_error(key)
        logger.info("Locality geocoding unavailable (error=%s).", type(error).__name__)
        return None

    _remember(key, point)
    return point


def _parse_point(results: object) -> GeoPoint | None:
    if not isinstance(results, list) or not results or not isinstance(results[0], dict):
        return None
    try:
        latitude = float(results[0]["lat"])
        longitude = float(results[0]["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return None
    display_name = results[0].get("display_name", "")
    return GeoPoint(
        latitude=latitude,
        longitude=longitude,
        display_name=display_name[:500] if isinstance(display_name, str) else "",
    )


def distance_km(first: GeoPoint, second: GeoPoint) -> float:
    """Return great-circle distance between two points using the haversine formula."""
    earth_radius_km = 6371.0088
    latitude_delta = math.radians(second.latitude - first.latitude)
    longitude_delta = math.radians(second.longitude - first.longitude)
    first_latitude = math.radians(first.latitude)
    second_latitude = math.radians(second.latitude)
    haversine = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(first_latitude)
        * math.cos(second_latitude)
        * math.sin(longitude_delta / 2) ** 2
    )
    return 2 * earth_radius_km * math.asin(math.sqrt(min(1.0, haversine)))
