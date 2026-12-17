import logging
import math
import os
import threading
import time
from collections import OrderedDict
from typing import Literal, TypedDict

import httpx

logger = logging.getLogger(__name__)

WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
WIKIPEDIA_ATTRIBUTION = "Wikipedia contributors"
WIKIPEDIA_LICENSE_NAME = "CC BY-SA"
WIKIPEDIA_LICENSE_URL = (
    "https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content"
)
SEARCH_RADIUS_METERS = 5000
MAX_RESULTS = 10
CACHE_TTL_SECONDS = 12 * 60 * 60
MAX_CACHE_ENTRIES = 256
REQUEST_INTERVAL_SECONDS = 1.0


class WikipediaListing(TypedDict):
    name: str
    category: str
    kind: Literal["activity"]
    latitude: float
    longitude: float
    page_id: int
    source_url: str


class WikipediaSearchError(Exception):
    """Raised when the Wikipedia geosearch cannot be completed reliably."""


class WikipediaPlaceSearch:
    def __init__(
        self,
        *,
        user_agent: str | None = None,
        api_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
        request_interval_seconds: float = REQUEST_INTERVAL_SECONDS,
        timeout: httpx.Timeout | None = None,
    ) -> None:
        self._user_agent = user_agent or os.environ.get(
            "TRIPPILOT_WIKIPEDIA_USER_AGENT",
            "TripPilotAI/0.1 (https://github.com)",
        )
        self._api_url = api_url or WIKIPEDIA_API_URL
        self._transport = transport
        self._request_interval_seconds = max(0.0, request_interval_seconds)
        self._timeout = timeout or httpx.Timeout(
            connect=3.0,
            read=12.0,
            write=3.0,
            pool=3.0,
        )
        self._lock = threading.Lock()
        self._cache: OrderedDict[
            tuple[float, float], tuple[float, list[WikipediaListing]]
        ] = OrderedDict()
        self._last_request_at = 0.0

    def search(self, latitude: float, longitude: float) -> list[WikipediaListing]:
        if (
            isinstance(latitude, bool)
            or isinstance(longitude, bool)
            or not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            raise ValueError("Coordinates must be valid latitude and longitude.")

        cache_key = (round(latitude, 6), round(longitude, 6))
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None and cached[0] > time.monotonic():
                self._cache.move_to_end(cache_key)
                return cached[1]

            listings = self._search_uncached(latitude, longitude)
            self._cache[cache_key] = (
                time.monotonic() + CACHE_TTL_SECONDS,
                listings,
            )
            self._cache.move_to_end(cache_key)
            while len(self._cache) > MAX_CACHE_ENTRIES:
                self._cache.popitem(last=False)
            return listings

    def _search_uncached(
        self,
        latitude: float,
        longitude: float,
    ) -> list[WikipediaListing]:
        headers = {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }
        params = {
            "action": "query",
            "list": "geosearch",
            "gscoord": f"{latitude:.6f}|{longitude:.6f}",
            "gsradius": SEARCH_RADIUS_METERS,
            "gslimit": MAX_RESULTS,
            "format": "json",
        }
        wait_seconds = self._request_interval_seconds - (
            time.monotonic() - self._last_request_at
        )
        if wait_seconds > 0:
            time.sleep(wait_seconds)

        try:
            with httpx.Client(
                headers=headers,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = client.get(self._api_url, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            logger.warning("Wikipedia geosearch timed out.")
            raise WikipediaSearchError(
                "Wikipedia geosearch timed out. Please try again later."
            ) from exc
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "Wikipedia geosearch returned HTTP %s.",
                exc.response.status_code,
            )
            if exc.response.status_code == 429:
                message = (
                    "Wikipedia is rate-limiting requests. Please try again "
                    "later."
                )
            else:
                message = (
                    "Wikipedia geosearch is temporarily unavailable. Please "
                    "try again later."
                )
            raise WikipediaSearchError(message) from exc
        except httpx.RequestError as exc:
            logger.warning(
                "Wikipedia geosearch request failed: %s",
                type(exc).__name__,
            )
            raise WikipediaSearchError(
                "Could not connect to Wikipedia geosearch. Please try again "
                "later."
            ) from exc
        except ValueError as exc:
            raise WikipediaSearchError(
                "Wikipedia geosearch returned invalid JSON."
            ) from exc
        finally:
            self._last_request_at = time.monotonic()

        if not isinstance(payload, dict):
            raise WikipediaSearchError(
                "Wikipedia geosearch returned an unexpected response."
            )
        error = payload.get("error")
        if isinstance(error, dict):
            if error.get("code") == "ratelimited":
                message = (
                    "Wikipedia is rate-limiting requests. Please try again "
                    "later."
                )
            else:
                message = (
                    "Wikipedia geosearch returned an API error. Please try "
                    "again later."
                )
            raise WikipediaSearchError(message)

        query = payload.get("query")
        pages = query.get("geosearch") if isinstance(query, dict) else None
        if not isinstance(pages, list):
            raise WikipediaSearchError(
                "Wikipedia geosearch returned an unexpected response."
            )

        listings: list[WikipediaListing] = []
        seen_page_ids: set[int] = set()
        for page in pages:
            listing = self._to_listing(page)
            if listing is None or listing["page_id"] in seen_page_ids:
                continue
            seen_page_ids.add(listing["page_id"])
            listings.append(listing)
            if len(listings) >= MAX_RESULTS:
                break
        return listings

    @staticmethod
    def _to_listing(value: object) -> WikipediaListing | None:
        if not isinstance(value, dict):
            return None

        page_id = value.get("pageid")
        title = value.get("title")
        if (
            not isinstance(page_id, int)
            or isinstance(page_id, bool)
            or page_id <= 0
            or not isinstance(title, str)
            or not title.strip()
        ):
            return None

        try:
            latitude = float(value["lat"])
            longitude = float(value["lon"])
        except (KeyError, TypeError, ValueError):
            return None
        if (
            not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            return None

        return {
            "name": title.strip(),
            "category": "Nearby Wikipedia article",
            "kind": "activity",
            "latitude": latitude,
            "longitude": longitude,
            "page_id": page_id,
            "source_url": f"https://en.wikipedia.org/?curid={page_id}",
        }


wikipedia_place_search = WikipediaPlaceSearch()
