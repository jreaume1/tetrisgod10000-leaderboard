"""A small client for TheCatAPI (https://thecatapi.com), sharing one connection."""
import random
from dataclasses import dataclass
from typing import Any

import httpx

from tetrisbot.config import CAT_API_URL


# What a failed request or an unexpected reply from TheCatAPI can raise
API_ERRORS = (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, AttributeError)


class CatAPIError(Exception):
    """TheCatAPI couldn't give us a cat (network error, bad status or unexpected reply)."""


@dataclass(frozen=True)
class BreedCat:
    """A random cat picture with its breed and a fact about the breed."""
    image_url: str
    breed: str
    fact: str


class CatAPI:
    """TheCatAPI client. Call `aclose()` when the bot shuts down."""

    def __init__(self, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = httpx.AsyncClient(base_url=CAT_API_URL, timeout=10,
                                         headers={"x-api-key": api_key}, transport=transport)
        self._breed_ids: dict[str, str] = {}  # breed name -> TheCatAPI breed ID, filled on first use
        self._catchable: frozenset[str] = frozenset()  # breeds that have photos, so /catfact can show them

    async def random_cat(self) -> BreedCat:
        """A random cat picture that has breed information."""
        try:
            response = await self._client.get("/images/search", params={"has_breeds": 1})
            response.raise_for_status()
            cat_info: dict[str, Any] = response.json()[0]
            breed: dict[str, Any] = cat_info["breeds"][0]
            facts = [text for text in (breed.get("description"), breed.get("history")) if text]
            return BreedCat(image_url=cat_info["url"], breed=breed["name"], fact=random.choice(facts))
        except API_ERRORS as err:
            raise CatAPIError(str(err) or type(err).__name__) from err

    async def breed_image(self, breed: str) -> str | None:
        """The URL of a random picture of this breed, or None if there isn't one (or TheCatAPI fails)."""
        try:
            breed_id = (await self._load_breed_ids()).get(breed)
            if breed_id is None:
                return None
            response = await self._client.get("/images/search", params={"breed_ids": breed_id})
            response.raise_for_status()
            images: list[dict[str, Any]] = response.json()
            return images[0]["url"] if images else None
        except API_ERRORS:
            return None

    async def breed_names(self) -> frozenset[str] | None:
        """Every breed TheCatAPI knows, or None if it can't be reached."""
        try:
            return frozenset(await self._load_breed_ids())
        except API_ERRORS:
            return None

    async def catchable_breeds(self) -> frozenset[str] | None:
        """The breeds /catfact can show (only those with photos), or None if TheCatAPI can't be reached."""
        try:
            await self._load_breed_ids()
        except API_ERRORS:
            return None
        return self._catchable

    async def _load_breed_ids(self) -> dict[str, str]:
        """Breed name -> TheCatAPI breed ID, fetched once and then kept."""
        if not self._breed_ids:
            response = await self._client.get("/breeds")
            response.raise_for_status()
            breeds: list[dict[str, Any]] = response.json()
            self._catchable = frozenset(item["name"] for item in breeds if item.get("reference_image_id"))
            self._breed_ids = {item["name"]: item["id"] for item in breeds}
        return self._breed_ids

    async def aclose(self) -> None:
        """Close the connection."""
        await self._client.aclose()
