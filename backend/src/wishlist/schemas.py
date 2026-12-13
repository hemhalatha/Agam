from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


def normalize_listing_url(value: str) -> str:
    url = value.strip()
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise ValueError("Enter a valid property listing URL.") from error

    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not hostname
        or not parsed.netloc
        or any(char.isspace() for char in hostname)
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("Property listing URLs must use HTTP or HTTPS without credentials.")

    scheme = parsed.scheme.lower()
    host = hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if port and not (scheme == "http" and port == 80) and not (
        scheme == "https" and port == 443
    ):
        host = f"{host}:{port}"
    return urlunsplit((scheme, host, parsed.path or "/", parsed.query, ""))


class PropertyFieldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(min_length=1, max_length=2048)
    quote: str = Field(min_length=1, max_length=600)

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        return normalize_listing_url(value)


class PropertyLocationEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component: Literal["locality", "city", "state", "pincode"]
    value: str = Field(min_length=1, max_length=200)
    source_type: Literal["listing_page", "structured_metadata", "url", "page_text"]
    source_url: str = Field(min_length=1, max_length=2048)
    quote: str = Field(default="", max_length=600)

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        return normalize_listing_url(value)


class PropertyLocationProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["missing", "url_supported", "verified_address", "conflicting"]
    locality: str = Field(default="", max_length=200)
    city: str = Field(default="", max_length=200)
    state: str = Field(default="", max_length=200)
    pincode: str = Field(default="", max_length=6)
    landmarks: list[str] = Field(default_factory=list, max_length=10)
    evidence: list[PropertyLocationEvidence] = Field(default_factory=list, max_length=20)


class PropertyDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_coverage: Literal["full", "snippet"] | None = None
    verification_status: Literal["verified", "unverified"] | None = None
    verification_notes: list[str] = Field(default_factory=list, max_length=10)
    exact_location: str | None = Field(default=None, max_length=500)
    location_provenance: PropertyLocationProvenance | None = None
    bhk: str | None = Field(default=None, max_length=200)
    floor: str | None = Field(default=None, max_length=200)
    building_age: str | None = Field(default=None, max_length=200)
    transaction_type: str | None = Field(default=None, max_length=80)
    price: str | None = Field(default=None, max_length=300)
    contact_details: str | None = Field(default=None, max_length=500)
    area: str | None = Field(default=None, max_length=200)
    parking: str | None = Field(default=None, max_length=200)
    balcony: str | None = Field(default=None, max_length=200)
    terrace: str | None = Field(default=None, max_length=200)
    facing: str | None = Field(default=None, max_length=200)
    bathrooms: str | None = Field(default=None, max_length=200)
    furnishing: str | None = Field(default=None, max_length=200)
    field_evidence: dict[str, PropertyFieldEvidence] = Field(
        default_factory=dict, max_length=15
    )
    approx_distance_km: float | None = Field(default=None, ge=0, le=20_000)
    distance_attribution: str | None = Field(default=None, max_length=200)

    @field_validator("field_evidence")
    @classmethod
    def validate_evidence_fields(
        cls, value: dict[str, PropertyFieldEvidence]
    ) -> dict[str, PropertyFieldEvidence]:
        allowed_fields = {
            "exact_location",
            "bhk",
            "floor",
            "building_age",
            "transaction_type",
            "price",
            "contact_details",
            "area",
            "parking",
            "balcony",
            "terrace",
            "facing",
            "bathrooms",
            "furnishing",
        }
        if not set(value).issubset(allowed_fields):
            raise ValueError("Evidence keys must refer to property detail fields.")
        return value


class WishlistItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=2048)
    summary: str = Field(default="", max_length=1000)
    details: PropertyDetails | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("A property title is required.")
        return title

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return normalize_listing_url(value)

    @field_validator("summary")
    @classmethod
    def clean_summary(cls, value: str) -> str:
        return value.strip()


class WishlistItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    url: str
    summary: str
    details: PropertyDetails | None = None
    saved_at: datetime


class WishlistItemEnvelope(BaseModel):
    data: WishlistItemResponse


class WishlistPage(BaseModel):
    data: list[WishlistItemResponse]
    meta: dict[str, Any]
