# TripPilot AI

TripPilot AI is a free-first, portfolio-ready travel-planning demo built with
Next.js, FastAPI, LangGraph, PostgreSQL, and public OpenStreetMap data. It
collects trip preferences, searches for nearby mapped places, calculates
budget allowances, and drafts a day-by-day itinerary. It clearly distinguishes
real map listings from unavailable fares, inventory, and prices.

> **Honest scope:** this is not a booking engine. Flight fares, hotel
> availability, supplier prices, and real reservations are not integrated.
> The Stripe feature is a separately approved $1 USD test-mode integration
> example, not a trip payment. Authentication and saved trips require a local
> PostgreSQL database and user-configured OAuth credentials.

## What is included

- Responsive React/Next.js interface with a trip form, planning results,
  provider disclosure, sign-in controls, and saved-trip history.
- FastAPI endpoints and interactive OpenAPI docs.
- LangGraph supervisor workflow with place discovery, arithmetic budget
  allowances, and a draft itinerary.
- OpenStreetMap/Nominatim/Overpass discovery and a clearly labeled Wikipedia
  article-reference fallback.
- Optional Google OpenID Connect and GitHub OAuth sign-in, secure server-side
  sessions, CSRF-protected writes, and ownership-checked saved trips.
- PostgreSQL SQLAlchemy models and reversible Alembic migrations.
- Explicit-approval Stripe test checkout, Docker Compose, GitHub Actions CI,
  and an MIT license.

## Architecture

```mermaid
flowchart LR
  Browser["Next.js / React / TypeScript"]
  API["FastAPI REST API"]
  Graph["LangGraph supervisor"]
  Flight["Flight agent<br/>not configured"]
  Places["Places agent"]
  Budget["Budget agent<br/>allowances only"]
  Itinerary["Itinerary agent<br/>OSM stops only"]
  OSM["Nominatim + regional Overpass"]
  Wiki["Wikipedia Geosearch fallback"]
  DB[("PostgreSQL<br/>users, sessions, saved plans")]
  OAuth["Google OIDC / GitHub OAuth"]
  Stripe["Stripe test-mode checkout<br/>separate $1 demo"]

  Browser <-->|"JSON + HttpOnly session cookie"| API
  API --> Graph
  Graph --> Flight
  Graph --> Places
  Graph --> Budget
  Graph --> Itinerary
  Places --> OSM
  Places -. "article references when OSM activity data are absent" .-> Wiki
  API <--> DB
  Browser <-->|"OAuth redirect"| OAuth
  OAuth --> API
  API -->|"create and verify test session"| Stripe
  Browser -->|"hosted redirect after explicit approval"| Stripe
```

### Project structure

```text
.
├── .github/workflows/ci.yml
├── backend/
│   ├── app/
│   │   ├── agents/              # LangGraph workflow and agent nodes
│   │   ├── providers/           # OpenStreetMap, Wikipedia, Stripe
│   │   ├── auth.py              # OAuth callbacks, sessions, CSRF
│   │   ├── database.py          # SQLAlchemy engine/session setup
│   │   ├── main.py              # FastAPI app and planning/payment routes
│   │   ├── models.py            # PostgreSQL ORM models
│   │   ├── saved_trips.py       # Owner-scoped saved-trip API
│   │   └── schemas.py           # Shared request/response validation
│   ├── migrations/              # Alembic environment and versions
│   └── tests/                   # Unit and API tests
├── frontend/
│   └── src/app/                 # Next.js pages, UI, and styles
├── backend/Dockerfile
├── frontend/Dockerfile
├── docker-compose.yml
├── .env.example
└── LICENSE
```

## Provider access and cost notes

- **Places:** Nominatim geocodes the destination; regional Overpass services
  return nearby OpenStreetMap features. They require no API key but are public,
  rate-limited services with no availability guarantee. Requests are user
  initiated, paced, and cached in process memory. Read the
  [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)
  and [Overpass API information](https://wiki.openstreetmap.org/wiki/Overpass_API).
- **Attribution:** OpenStreetMap data is under ODbL. The UI links its
  [attribution and license](https://www.openstreetmap.org/copyright).
- **Activities fallback:** Wikipedia Geosearch supplies nearby English article
  links, not verified attractions, hours, or services. Read the
  [Geosearch API docs](https://www.mediawiki.org/wiki/API:Geosearch) and
  [reuse guidance](https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content).
- **Flights and hotels:** no provider with suitable, verified free access and
  sandbox terms was selected. There are no live fares, room inventory, ratings,
  or supplier price comparisons.
- **OAuth:** Google requests only `openid email profile`; it does not request
  Gmail access. GitHub requests `read:user user:email`. Provider credentials
  must be created by the developer and are not included.
- **Payments:** Stripe is optional and requires a Stripe account and a test
  secret key. Stripe test transactions do not move funds. The checkout is a
  generic $1 test item, requires a deliberate approval checkbox, rejects live
  keys, and never creates a trip booking. See
  [Stripe testing](https://docs.stripe.com/testing) and
  [pricing](https://stripe.com/pricing) before using any live service.

## Requirements

- Windows PowerShell examples below; Python 3.11+ and Node.js 22.
- Docker Desktop / Docker Compose v2 for the one-command local stack.
- OAuth credentials only if you want to test Google or GitHub sign-in.
- No OpenAI, flight, hotel, or activity-provider key is required for the
  current planning workflow.

## Local setup with Docker Compose

From the repository root, create a local-only environment file:

```powershell
Copy-Item .env.example .env
```

Generate a random value for `TRIPPILOT_OAUTH_STATE_SECRET` (at least 32
characters) with:

```powershell
py -c "import secrets; print(secrets.token_hex(32))"
```

Paste the generated value into `TRIPPILOT_OAUTH_STATE_SECRET` in `.env`.
Generate a separate random hex value for `POSTGRES_PASSWORD` with the same
command. For running the API directly on your machine, also update
`DATABASE_URL` to use that same database password. Compose overrides the URL
to use the `db` service hostname.

Optional OAuth setup:

1. Register a Google OAuth client and add
   `http://localhost:8000/api/v1/auth/google/callback` as an authorized
   redirect URI.
2. Register a GitHub OAuth App and set its callback URL to
   `http://localhost:8000/api/v1/auth/github/callback`.
3. Add the client IDs and secrets to the ignored `.env` file. Keep the scopes
   minimal; TripPilot does not need Gmail access.

Start the local app:

```powershell
docker compose up --build
```

Open `http://localhost:3000`. The API docs are at
`http://localhost:8000/docs`. Use `localhost` consistently for both apps so
the browser's same-site session cookies work. PostgreSQL data persists in the
`postgres_data` Compose volume. `docker compose down` stops the services but
keeps that volume.

The Compose stack is intended for local development, not public production
hosting. Configure TLS, secure cookies, a secret manager, restricted CORS,
backups, and production-grade rate limits before any public deployment.

## Run without Docker

Install dependencies and migrate an already-running local PostgreSQL database:

```powershell
py -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
Set-Location backend
$env:DATABASE_URL = "postgresql+psycopg://trippilot:<password>@localhost:5432/trippilot"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --env-file ..\.env
```

Replace `<password>` with the same generated `POSTGRES_PASSWORD` value from
`.env` before running the migration command.

In another PowerShell terminal:

```powershell
Set-Location frontend
Copy-Item ..\.env.example .env.local
npm.cmd ci
npm.cmd run dev
```

`npm.cmd` avoids PowerShell's script-execution restriction on `npm.ps1`.
`DATABASE_URL` must point to a running PostgreSQL instance. Without a database
and OAuth credentials, planning still works; sign-in and saved trips remain
disabled. Never place secrets in `NEXT_PUBLIC_*` variables.

## API overview

All routes are also documented in Swagger UI at `/docs`.

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/health` | API liveness check |
| `POST` | `/api/v1/trips/validate` | Validate trip inputs without a live search |
| `POST` | `/api/v1/trips/plan` | Run the LangGraph planning workflow |
| `GET` | `/api/v1/auth/providers` | Report which OAuth providers are configured |
| `GET` | `/api/v1/auth/me` | Return current sign-in status and CSRF token |
| `GET` | `/api/v1/auth/{provider}/login` | Start Google or GitHub sign-in |
| `GET` | `/api/v1/auth/{provider}/callback` | Handle the matching OAuth callback |
| `POST` | `/api/v1/auth/logout` | Revoke the current session; requires `X-CSRF-Token` |
| `GET` | `/api/v1/trips/saved` | List up to 50 trips owned by the signed-in user |
| `POST` | `/api/v1/trips/saved` | Save a planning snapshot; requires sign-in and CSRF token |
| `GET` | `/api/v1/trips/saved/{trip_id}` | Retrieve an owned saved-trip snapshot |
| `DELETE` | `/api/v1/trips/saved/{trip_id}` | Delete an owned saved trip; requires CSRF token |
| `POST` | `/api/v1/payments/test-checkout` | Create the explicitly approved standalone Stripe test session |
| `GET` | `/api/v1/payments/test-checkout/{session_id}` | Revalidate Stripe test-session status |

Saved trips contain the submitted trip and planning response as a snapshot.
They are not reservations or booking records. Protected writes require both
the HttpOnly session cookie and a matching CSRF cookie/header.
For OAuth routes, `{provider}` is either `google` or `github`.

## Tests and CI

Run the backend tests:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Run frontend lint, type-check, and production build:

```powershell
Set-Location frontend
npm.cmd run lint
npx.cmd tsc --noEmit
npm.cmd run build
```

Provider tests use mocks and do not call public APIs or charge accounts.
Authentication tests use SQLite and mocked OAuth identities. GitHub Actions
runs backend tests on Python 3.11 and 3.13 and builds the frontend on Node 22.
No provider credentials are needed in CI.

## Screenshots

Desktop:

![TripPilot desktop planner](docs/screenshots/trippilot-home.png)

Mobile:

![TripPilot mobile planner](docs/screenshots/trippilot-mobile.png)

These screenshots show the interface only; they do not imply live flight
prices, availability, or bookings.

## Deployment status and instructions

No cloud resources have been created, no paid deployment has been run, and no
GitHub remote is configured by this project workspace. Review current hosting,
database, OAuth, and provider pricing before deployment; no cloud service is
assumed to be free.

For a deployment, use the included images as a starting point and:

1. Provide PostgreSQL through a managed or self-hosted service and run
   `alembic upgrade head` as a release step.
2. Store database/OAuth/Stripe test credentials in the host's secret manager,
   never in image layers or frontend variables.
3. Set `NEXT_PUBLIC_API_BASE_URL` to the public HTTPS API origin at frontend
   build time. Set the exact production frontend origin in
   `TRIPPILOT_CORS_ORIGINS`.
4. Enable `TRIPPILOT_SESSION_COOKIE_SECURE=true`, configure HTTPS and OAuth
   callback URLs, and review rate limiting, logging, backups, and monitoring.
   Keep the frontend and API on the same site for the current SameSite=Lax
   cookies; do not weaken cookie settings just to support unrelated domains.
5. Test sign-in, session expiry, ownership checks, migrations, and the health
   endpoint before inviting users. Do not enable live payments or bookings.

## Security and limitations

- `.env.example` is a template. `.env`, `.env.local`, keys, and local database
  files are ignored. Generate strong local secrets; never commit them.
- Session cookies are HttpOnly, SameSite=Lax, and seven days in duration.
  Session and CSRF token values are stored hashed in the database. Protected
  writes check CSRF and user ownership.
- OAuth identities store provider ID, email, and display name. Provider access
  tokens are not persisted.
- Stripe Checkout is hosted by Stripe; TripPilot never receives or stores card
  numbers. Its test checkout is separate from trip planning and requires
  explicit user approval.
- Only the destination is sent to public place services. Do not submit
  confidential or personal data as a destination.
- Map coverage is incomplete and public endpoints can be unavailable. A live
  Tokyo query previously returned OSM listings; that single run is not an
  availability guarantee.
- OSM map points do not contain guaranteed lodging availability, ratings,
  prices, or services. Wikipedia links are references, not verified activities.
- Budget values are arithmetic allowances only; there are no supplier prices,
  currency conversion, verified remaining budgets, or affordability checks.
- Itinerary stops are mapped OSM activities, preference-matched by category;
  they are not route- or time-optimized and have no hours or availability.
- The process-local public-service cache and rate limiter are designed for a
  single local worker. Add shared cache, request throttling, monitoring, and
  abuse protection before public production use.
- Docker Compose and CI files are included, but Docker image execution and
  remote GitHub Actions cannot be verified from this environment.

## License

MIT. See [LICENSE](LICENSE).
