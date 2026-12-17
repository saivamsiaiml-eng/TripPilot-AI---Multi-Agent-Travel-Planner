# TripPilot AI

TripPilot AI is an AI-assisted travel planner in development. Its goal is to
help travelers compare trip options, build a personalized itinerary, and stay
within a budget.

## Project status

**Phase 5: transparent budget allowances and itinerary drafts.** The workflow
uses only real OpenStreetMap activity listings as itinerary stops and prioritizes
matching categories for selected preferences. It computes daily and
per-traveler budget allowances from the user's budget, but has no prices to
confirm actual affordability. Wikipedia article links remain research
references, not itinerary stops. Flight fares, accommodation availability,
prices, ratings, payment, and booking are not provided.

## Architecture

```text
Browser (Next.js / React / TypeScript / Tailwind)
            | HTTP + JSON
            v
FastAPI (validation, API documentation, CORS)
            | POST /api/v1/trips/plan
            v
LangGraph supervisor
    |-- Flight agent: explicitly unavailable; no free fare source selected
    |-- Nominatim: geocode the submitted destination only
    |       |
    |       v
    |   Regional Overpass API: named OpenStreetMap places within 2.5 km
    |       +-- Accommodation agent: mapped lodging locations
    |       +-- Activity agent: mapped attractions, parks, cafes, restaurants
    |             \-- Wikipedia Geosearch fallback: nearby English articles
    |-- Budget agent: per-day/per-traveler allowances, not price estimates
    |-- Itinerary agent: OSM activity stops distributed over trip dates
    v
Supervisor reports available, unknown, and unavailable data honestly
```

### Provider and cost decisions

The selected providers use public OpenStreetMap data; TripPilot does not use a
paid provider, set up a billing account, or require an API key for this phase.
The user must submit a trip request to trigger the search; there are no
background or scheduled queries.

- [Nominatim](https://operations.osmfoundation.org/policies/nominatim/) is used
  for destination geocoding only. Its public service policy allows at most one
  request per second per application, requires an identifying User-Agent and
  attribution, and prohibits autocomplete. TripPilot serializes upstream
  requests and keeps a 12-hour in-memory cache.
- [Overpass API](https://wiki.openstreetmap.org/wiki/Overpass_API) is queried
  once per uncached destination through the free, no-key
  [DRESEL regional instances](https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances).
  Nominatim's country code selects the regional endpoint; Russia, Kazakhstan,
  and Turkey are routed by longitude. Searches use a 2.5 km radius and return
  at most 100 map elements. The public service documents a limit of four
  parallel queries per IP per region, may be busy, and has no availability
  guarantee. TripPilot serializes requests within a process and reports
  temporary errors rather than substituting sample data.
- [OpenStreetMap data](https://www.openstreetmap.org/copyright) is licensed
  under ODbL. The interface links the required attribution and license. These
  map points do not provide room inventory, availability, ratings, or prices.
- [Wikipedia's Geosearch API](https://www.mediawiki.org/wiki/API:Geosearch) is
  used only when OSM activity results are absent. It returns nearby
  geotagged English Wikipedia article links, not verified attractions,
  activities, hours, or services. Requests are cached and paced, use a
  descriptive `TRIPPILOT_WIKIPEDIA_USER_AGENT`, and the interface links both
  each article and the applicable
  [reuse guidance](https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content).
  Article text is not copied into TripPilot.
- A no-cost live flight-fare provider has not been verified. Amadeus developer
  pages did not expose current sandbox limits during provider research, so the
  app does not call it. Providers with published order or excess-search fees
  (such as Duffel) are excluded from this free-only implementation.

## Local API

- `GET /health` checks that the API is running.
- `POST /api/v1/trips/validate` validates trip details without external calls.
-   `POST /api/v1/trips/plan` runs the supervisor, searches public map and
  article data for the destination, and returns lodging, activity, flight,
  budget-allowance, and itinerary reports. If Overpass is unavailable but
  geocoding succeeds, the workflow reports lodging as unavailable and tries
  Wikipedia for clearly labeled article references. Those references are not
  used as itinerary stops.
- `http://127.0.0.1:8000/docs` provides interactive OpenAPI documentation.

The planning endpoint returns `partial` because it cannot retrieve flight fares,
hotel availability, or prices. Provider outages are reported per agent; no
synthetic success results are substituted.

The budget report calculates the submitted total divided by travelers and
calendar days. These are arithmetic allowances only: actual costs, affordability,
and remaining budget stay unknown until a price provider is available. The
day-by-day itinerary uses only actual OpenStreetMap activity listings, orders
preference-matched categories first, and distributes stops across calendar days.
It does not estimate travel time, opening hours, route quality, activity cost, or
availability. Trips longer than 90 calendar days receive budget calculations
but no generated daily itinerary.

## Development setup (Windows PowerShell)

Use two PowerShell terminals from the repository root.

### 1. Start the API

```powershell
py -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --env-file ..\.env.example
```

The API listens at `http://127.0.0.1:8000`. Its interactive API documentation
is at `http://127.0.0.1:8000/docs`.

### 2. Start the web app

```powershell
Set-Location frontend
Copy-Item ..\.env.example .env.local
npm.cmd run dev
```

Open `http://localhost:3000`. `npm.cmd` is used because this environment blocks
the `npm.ps1` PowerShell script.

### 3. Run checks

From the repository root:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests
Set-Location frontend
npm.cmd run lint
npm.cmd run build
```

Backend provider tests use `httpx.MockTransport`; they do not call public data
services. Live searches only run when you submit the planning form. The API
reads `TRIPPILOT_CORS_ORIGINS` from its environment; local defaults allow the
two common localhost origins on port 3000. The optional
`TRIPPILOT_OSM_USER_AGENT` setting can identify your public project and contact.
Regional Overpass routing is automatic. Set `TRIPPILOT_NOMINATIM_URL` or
`TRIPPILOT_OVERPASS_URL` only to use a compatible alternate public endpoint.
Replace the sample
`TRIPPILOT_WIKIPEDIA_USER_AGENT` with a descriptive project URL or contact
before publishing requests.
The frontend reads `NEXT_PUBLIC_API_BASE_URL` and defaults to
`http://127.0.0.1:8000`.

## Security and data handling

- Never put credentials or real API keys in source control.
- `.env.example` contains local-development settings only.
- Requests are processed in memory; the app does not persist trip details or
  provider results.
- Only the destination is sent to the public geocoder; dates, budget, traveler
  count, origin, and preferences are not sent to OSM.
- Do not send personal or confidential data to public geocoding/map services.
- No payment or booking action exists.

## Current limitations

- OpenStreetMap coverage and names vary by destination; the 2.5 km query is a
  limited nearby map listing, not a complete or ranked search.
- The in-memory rate limiter and cache are process-local and intended for a
  single local development worker. Do not expose this public endpoint to
  uncontrolled production traffic; usage limits apply across the whole app.
- Public regional Overpass instances do not guarantee availability. The
  workflow tries Wikipedia Geosearch for nearby article references when OSM
  activity data are unavailable; these are not confirmed attractions or
  reservations.
- A live Tokyo planning request verified automatic Asia-region routing and
  returned 90 mapped activity listings and 7 mapped accommodation features.
  The itinerary draft used the returned OSM activities. This confirms one
  successful request, not ongoing endpoint availability or listing quality.
- Wikipedia results are limited to English articles with coordinates. Coverage
  is sparse and does not provide curated activities, accommodation inventory,
  prices, ratings, opening hours, or bookings. A failed Wikipedia request is
  reported as unavailable; no fabricated entries are shown.
- There are no flight fares, hotel room inventory, ratings, prices, currency
  conversion, or availability checks. Budget allowances do not prove a trip
  fits the budget.
- Itinerary stops are only mapped OSM activities. Preference matching is a
  category heuristic, and stops are not route- or time-optimized. Days remain
  empty if there are no OSM activity listings; Wikipedia articles are not used
  as stops.
- Interactive maps, authentication, saved trips, and booking are future work.
- Docker, CI, deployment, and portfolio screenshots are also future phases.
