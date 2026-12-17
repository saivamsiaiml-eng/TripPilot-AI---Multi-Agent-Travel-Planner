import logging
import math
import os
import threading
import time
from collections import OrderedDict
from typing import Literal, TypedDict

import httpx

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_BASE_URL = "https://ovp.dresel.systems"
OVERPASS_ENDPOINTS = {
    "europe": f"{OVERPASS_BASE_URL}/api/interpreter",
    "north_america": f"{OVERPASS_BASE_URL}/api-na/interpreter",
    "central_america": f"{OVERPASS_BASE_URL}/api-ca/interpreter",
    "south_america": f"{OVERPASS_BASE_URL}/api-sa/interpreter",
    "africa": f"{OVERPASS_BASE_URL}/api-af/interpreter",
    "asia": f"{OVERPASS_BASE_URL}/api-as/interpreter",
    "oceania": f"{OVERPASS_BASE_URL}/api-oc/interpreter",
}
OVERPASS_TIMEOUT = httpx.Timeout(
    connect=3.0,
    read=20.0,
    write=3.0,
    pool=3.0,
)
COUNTRY_REGIONS = {
    "europe": frozenset(
        "ad al at ax ba be bg by ch cy cz de dk ee es fi fo fr gb gg gi gr "
        "hr hu ie im is it je li lt lu lv mc md me mk mt nl no pl pt ro rs "
        "se si sk sm ua va xk".split()
    ),
    "north_america": frozenset("bm ca gl pm us".split()),
    "central_america": frozenset(
        "ag ai aw bb bq bs bz cr cu cw dm do gd gp gt ht hn jm kn ky lc mf "
        "mq ms mx ni pa pr sx tc tt vc vg vi".split()
    ),
    "south_america": frozenset(
        "ar bo br cl co ec fk gf gs gy pe py sr uy ve".split()
    ),
    "africa": frozenset(
        "ao bf bi bj bw cd cf cg ci cm cv dj dz eg eh er et ga gh gm gn gq "
        "gw io ke km lr ls ly ma mg ml mr mu mw mz na ne ng re rw sc sd sh "
        "sl sn so ss st sz td tg tn tz ug yt za zm zw".split()
    ),
    "asia": frozenset(
        "af ae am az bd bh bn bt cn ge hk id in iq ir il jo jp kg kh kp kr "
        "kw kz la lb lk mm mn mo mv my np om ph pk ps qa sa sg sy tj tl tm "
        "tw uz vn ye".split()
    ),
    "oceania": frozenset(
        "as au cc ck cx fj fm gu hm ki mh mp nc nf nr nu nz pf pg pn pw sb "
        "tk to tv um vu wf ws".split()
    ),
}
OSM_ATTRIBUTION = "© OpenStreetMap contributors"
OSM_LICENSE_URL = "https://www.openstreetmap.org/copyright"
SEARCH_RADIUS_METERS = 2500
MAX_RESULTS = 100
CACHE_TTL_SECONDS = 12 * 60 * 60
MAX_CACHE_ENTRIES = 256
REQUEST_INTERVAL_SECONDS = 1.0
LODGING_TYPES = {
    "hotel",
    "hostel",
    "guest_house",
    "motel",
    "apartment",
    "chalet",
    "camp_site",
}


class PlaceListing(TypedDict):
    name: str
    category: str
    kind: Literal["activity", "accommodation"]
    latitude: float
    longitude: float
    osm_type: Literal["node", "way", "relation"]
    osm_id: int
    source_url: str


class PlaceSearchResult(TypedDict):
    destination: str
    latitude: float | None
    longitude: float | None
    activities: list[PlaceListing]
    accommodations: list[PlaceListing]


class PlaceSearchError(Exception):
    """Raised when an upstream OSM search cannot be completed reliably."""

    def __init__(
        self,
        message: str,
        *,
        coordinates: tuple[float, float] | None = None,
    ) -> None:
        super().__init__(message)
        self.coordinates = coordinates


class OpenStreetMapPlaceSearch:
    def __init__(
        self,
        *,
        user_agent: str | None = None,
        nominatim_url: str | None = None,
        overpass_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
        request_interval_seconds: float = REQUEST_INTERVAL_SECONDS,
        timeout: httpx.Timeout | None = None,
    ) -> None:
        self._user_agent = user_agent or os.environ.get(
            "TRIPPILOT_OSM_USER_AGENT",
            "TripPilotAI/0.1 (open-source travel planner)",
        )
        self._nominatim_url = nominatim_url or os.environ.get(
            "TRIPPILOT_NOMINATIM_URL",
            NOMINATIM_URL,
        )
        self._overpass_url_override = overpass_url or os.environ.get(
            "TRIPPILOT_OVERPASS_URL"
        )
        self._transport = transport
        self._request_interval_seconds = max(0.0, request_interval_seconds)
        self._timeout = timeout or httpx.Timeout(
            connect=3.0,
            read=12.0,
            write=3.0,
            pool=3.0,
        )
        self._overpass_timeout = timeout or OVERPASS_TIMEOUT
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, tuple[float, PlaceSearchResult]] = (
            OrderedDict()
        )
        self._last_request_at = 0.0

    def search(self, destination: str) -> PlaceSearchResult:
        cache_key = destination.strip().casefold()
        if not cache_key:
            raise ValueError("Destination must not be empty.")

        with self._lock:
            cached = self._cache.get(cache_key)
            now = time.monotonic()
            if cached is not None and cached[0] > now:
                self._cache.move_to_end(cache_key)
                return cached[1]

            result = self._search_uncached(destination.strip())
            self._cache[cache_key] = (
                time.monotonic() + CACHE_TTL_SECONDS,
                result,
            )
            self._cache.move_to_end(cache_key)
            while len(self._cache) > MAX_CACHE_ENTRIES:
                self._cache.popitem(last=False)
            return result

    def _search_uncached(self, destination: str) -> PlaceSearchResult:
        headers = {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }
        with httpx.Client(
            headers=headers,
            timeout=self._timeout,
            transport=self._transport,
        ) as client:
            geocoded = self._request(
                client,
                self._nominatim_url,
                params={
                    "q": destination,
                    "format": "jsonv2",
                    "limit": 1,
                    "addressdetails": 1,
                },
            )
            if not isinstance(geocoded, list):
                raise PlaceSearchError(
                    "OpenStreetMap geocoding returned an unexpected response."
                )
            if not geocoded:
                return {
                    "destination": destination,
                    "latitude": None,
                    "longitude": None,
                    "activities": [],
                    "accommodations": [],
                }

            result = geocoded[0]
            if not isinstance(result, dict):
                raise PlaceSearchError(
                    "OpenStreetMap geocoding returned invalid coordinates."
                )
            try:
                latitude = float(result["lat"])
                longitude = float(result["lon"])
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                raise PlaceSearchError(
                    "OpenStreetMap geocoding returned invalid coordinates."
                ) from exc
            if (
                not math.isfinite(latitude)
                or not math.isfinite(longitude)
                or not -90 <= latitude <= 90
                or not -180 <= longitude <= 180
            ):
                raise PlaceSearchError(
                    "OpenStreetMap geocoding returned invalid coordinates."
                )

            address = result.get("address")
            country_code = (
                address.get("country_code")
                if isinstance(address, dict)
                else None
            )
            overpass_query = self._build_overpass_query(latitude, longitude)
            try:
                overpass_url = self._overpass_url_override or (
                    self._regional_overpass_url(country_code, longitude)
                )
                response = self._request(
                    client,
                    overpass_url,
                    method="POST",
                    data={"data": overpass_query},
                    timeout=self._overpass_timeout,
                )
            except PlaceSearchError as exc:
                raise PlaceSearchError(
                    str(exc),
                    coordinates=(latitude, longitude),
                ) from exc

        if not isinstance(response, dict) or not isinstance(
            response.get("elements"), list
        ):
            raise PlaceSearchError(
                "OpenStreetMap places returned an unexpected response.",
                coordinates=(latitude, longitude),
            )

        activities: list[PlaceListing] = []
        accommodations: list[PlaceListing] = []
        seen: set[tuple[str, int]] = set()
        for element in response["elements"]:
            listing = self._to_listing(element)
            if listing is None:
                continue
            identifier = (listing["osm_type"], listing["osm_id"])
            if identifier in seen:
                continue
            seen.add(identifier)
            if listing["kind"] == "accommodation":
                accommodations.append(listing)
            else:
                activities.append(listing)
            if len(activities) + len(accommodations) >= MAX_RESULTS:
                break

        return {
            "destination": destination,
            "latitude": latitude,
            "longitude": longitude,
            "activities": activities,
            "accommodations": accommodations,
        }

    @staticmethod
    def _regional_overpass_url(
        country_code: object,
        longitude: float,
    ) -> str:
        if not isinstance(country_code, str):
            raise PlaceSearchError(
                "Could not determine a regional OpenStreetMap search endpoint "
                "for this destination."
            )

        normalized_code = country_code.casefold()
        if normalized_code == "ru":
            region = "europe" if longitude < 60 else "asia"
        elif normalized_code == "kz":
            region = "europe" if longitude < 60 else "asia"
        elif normalized_code == "tr":
            region = "europe" if longitude < 30 else "asia"
        else:
            region = next(
                (
                    name
                    for name, country_codes in COUNTRY_REGIONS.items()
                    if normalized_code in country_codes
                ),
                None,
            )

        if region is None:
            raise PlaceSearchError(
                "No free regional OpenStreetMap search endpoint is configured "
                "for this destination. Set TRIPPILOT_OVERPASS_URL to a "
                "compatible endpoint."
            )
        return OVERPASS_ENDPOINTS[region]

    @staticmethod
    def _build_overpass_query(latitude: float, longitude: float) -> str:
        location = f"{latitude:.6f},{longitude:.6f}"
        return (
            "[out:json][timeout:10];"
            "("
            f'nwr(around:{SEARCH_RADIUS_METERS},{location})'
            '["tourism"~"^(attraction|museum|gallery|viewpoint|theme_park|zoo|aquarium|hotel|hostel|guest_house|motel|apartment|chalet|camp_site)$"];'
            f'nwr(around:{SEARCH_RADIUS_METERS},{location})'
            '["historic"~"^(monument|memorial|castle|ruins|archaeological_site|fort|city_gate|city_walls)$"];'
            f'nwr(around:{SEARCH_RADIUS_METERS},{location})'
            '["leisure"~"^(park|garden)$"];'
            f'nwr(around:{SEARCH_RADIUS_METERS},{location})'
            '["amenity"~"^(restaurant|cafe)$"];'
            ");out body center 100;"
        )

    def _request(
        self,
        client: httpx.Client,
        url: str,
        *,
        method: str = "GET",
        params: dict[str, str | int] | None = None,
        data: dict[str, str] | None = None,
        timeout: httpx.Timeout | None = None,
    ) -> object:
        wait_seconds = self._request_interval_seconds - (
            time.monotonic() - self._last_request_at
        )
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        self._last_request_at = time.monotonic()

        try:
            response = client.request(
                method,
                url,
                params=params,
                data=data,
                timeout=timeout or self._timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.TimeoutException as exc:
            logger.warning("OpenStreetMap request timed out.")
            raise PlaceSearchError(
                "OpenStreetMap search timed out. Please try again later."
            ) from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            logger.warning(
                "OpenStreetMap returned HTTP %s.",
                status_code,
            )
            if status_code == 429:
                message = (
                    "OpenStreetMap is rate-limiting requests. Please try again "
                    "later."
                )
            else:
                message = (
                    "OpenStreetMap is temporarily unavailable. Please try "
                    "again later."
                )
            raise PlaceSearchError(message) from exc
        except httpx.RequestError as exc:
            logger.warning(
                "OpenStreetMap request failed: %s",
                type(exc).__name__,
            )
            raise PlaceSearchError(
                "Could not connect to OpenStreetMap. Please try again later."
            ) from exc
        except ValueError as exc:
            raise PlaceSearchError(
                "OpenStreetMap returned invalid JSON."
            ) from exc

        self._last_request_at = time.monotonic()
        return payload

    @staticmethod
    def _to_listing(element: object) -> PlaceListing | None:
        if not isinstance(element, dict):
            return None

        tags = element.get("tags")
        if not isinstance(tags, dict):
            return None
        name = tags.get("name:en") or tags.get("name")
        if not isinstance(name, str) or not name.strip():
            return None

        osm_type = element.get("type")
        osm_id = element.get("id")
        if (
            osm_type not in {"node", "way", "relation"}
            or not isinstance(osm_id, int)
            or isinstance(osm_id, bool)
            or osm_id <= 0
        ):
            return None

        coordinates = element if osm_type == "node" else element.get("center")
        if not isinstance(coordinates, dict):
            return None
        try:
            latitude = float(coordinates["lat"])
            longitude = float(coordinates["lon"])
        except (KeyError, TypeError, ValueError):
            return None
        if (
            not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            return None

        tourism = tags.get("tourism")
        amenity = tags.get("amenity")
        historic = tags.get("historic")
        leisure = tags.get("leisure")
        if tourism in LODGING_TYPES:
            kind: Literal["activity", "accommodation"] = "accommodation"
            category = str(tourism).replace("_", " ").title()
        else:
            kind = "activity"
            category_value = tourism or historic or leisure or amenity or "place"
            category = str(category_value).replace("_", " ").title()

        return {
            "name": name.strip(),
            "category": category,
            "kind": kind,
            "latitude": latitude,
            "longitude": longitude,
            "osm_type": osm_type,
            "osm_id": osm_id,
            "source_url": (
                f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
            ),
        }


place_search = OpenStreetMapPlaceSearch()
