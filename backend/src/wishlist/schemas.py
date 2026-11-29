from datetime import datetime
from typing import Any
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


class WishlistItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=2048)
    summary: str = Field(default="", max_length=1000)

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
    saved_at: datetime


class WishlistItemEnvelope(BaseModel):
    data: WishlistItemResponse


class WishlistPage(BaseModel):
    data: list[WishlistItemResponse]
    meta: dict[str, Any]
