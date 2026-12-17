# TripPilot AI

TripPilot AI is an AI-assisted travel planner in development. Its goal is to
help travelers compare trip options, build a personalized itinerary, and stay
within a budget.

## Project status

**Phase 4: free/open-data place search.** The local LangGraph workflow searches
OpenStreetMap for nearby named lodging and activity points of interest.
Flight fares, accommodation availability, prices, ratings, payment, and booking
are not provided.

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
    |   Overpass API: named OpenStreetMap places within 5 km
    |       +-- Accommodation agent: mapped lodging locations
    |       +-- Activity agent: attractions, parks, cafes, restaurants
    v
Budget agent: no total without actual price data
            |
            v
Supervisor reports available and unavailable data honestly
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
  once per uncached destination, with a 5 km radius and at most 100 returned
  map elements. Public community servers can be busy and have no availability
  guarantee; temporary errors are reported rather than replaced with sample
  data.
- [OpenStreetMap data](https://www.openstreetmap.org/copyright) is licensed
  under ODbL. The interface links the required attribution and license. These
  map points do not provide room inventory, availability, ratings, or prices.
- A no-cost live flight-fare provider has not been verified. Amadeus developer
  pages did not expose current sandbox limits during provider research, so the
  app does not call it. Providers with published order or excess-search fees
  (such as Duffel) are excluded from this free-only implementation.

## Local API

- `GET /health` checks that the API is running.
- `POST /api/v1/trips/validate` validates trip details without external calls.
- `POST /api/v1/trips/plan` runs the supervisor, fetches open-map data for the
  destination, and returns separate lodging, activity, flight, and budget
  reports.
- `http://127.0.0.1:8000/docs` provides interactive OpenAPI documentation.

The planning endpoint returns `partial` because it can list OSM map features but
cannot retrieve flight fares or hotel availability. An upstream provider error
returns HTTP 503; no synthetic success results are substituted.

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

Backend provider tests use `httpx.MockTransport`; they do not call the public
OpenStreetMap services. Live OSM queries only run when you submit the planning
form. The API reads `TRIPPILOT_CORS_ORIGINS` from its environment; local defaults
allow the two common localhost origins on port 3000. The optional
`TRIPPILOT_OSM_USER_AGENT` setting can identify your public project and contact.
Set `TRIPPILOT_NOMINATIM_URL` or `TRIPPILOT_OVERPASS_URL` to switch public
endpoints if needed, without changing code.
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
- No payment or booking action exists in this phase.

## Current limitations

- OpenStreetMap coverage and names vary by destination; the 5 km query is a
  limited nearby map listing, not a complete or ranked search.
- The in-memory rate limiter and cache are process-local and intended for a
  single local development worker. Do not expose this public endpoint to
  uncontrolled production traffic; usage limits apply across the whole app.
- In the current live smoke test, Nominatim geocoded Tokyo but the public
  Overpass endpoints timed out or returned server errors. The application
  returned an error instead of invented listings. Automated tests use mocked
  HTTP responses; live Overpass availability remains unverified.
- There are no flight fares, hotel room inventory, ratings, prices, currency
  conversion, or availability checks; budget estimates remain unavailable.
- Maps, personalized itineraries, authentication, saved trips, and booking are
  future work.
- Docker, CI, deployment, and portfolio screenshots are also future phases.
