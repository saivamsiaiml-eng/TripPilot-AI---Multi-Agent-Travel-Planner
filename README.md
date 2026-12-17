# TripPilot AI

TripPilot AI is an AI-assisted travel planner in development. Its goal is to
help travelers compare trip options, build a personalized itinerary, and stay
within a budget.

## Project status

**Phase 3: local LangGraph orchestration.** The web form sends a validated trip
to a local multi-agent workflow. Search nodes currently report that no providers
are configured; no live travel searches, saved trips, or bookings are performed.

## Architecture

```text
Browser (Next.js / React / TypeScript / Tailwind)
            | HTTP + JSON
            v
FastAPI (validation, API documentation, CORS)
            | POST /api/v1/trips/plan
            v
LangGraph supervisor
    |-- Flight agent --------\
    |-- Accommodation agent --+-- parallel, provider-disconnected nodes
    |-- Activity agent -------/
    v
Budget agent (no real prices yet)
            |
            v
Supervisor summary (incomplete until providers are configured)

Later: provider adapters, PostgreSQL, Redis, and approval-gated booking
```

LangGraph is an MIT-licensed open-source library and runs locally here. The
workflow uses no LLM API, hosted LangSmith service, or paid provider; tracing is
disabled in the sample environment. Nodes are deterministic scaffolding, not
autonomous AI recommendations. External travel
and payment providers will be isolated behind adapters; we will check
availability, access requirements, pricing, and sandbox support before choosing
any. Prices must be revalidated and users must explicitly approve booking or
payment actions.

## Local API

- `GET /health` checks that the API is running.
- `POST /api/v1/trips/validate` validates trip details without running the graph.
- `POST /api/v1/trips/plan` dispatches flight, accommodation, and activity
  nodes in parallel, then passes their results to the budget and supervisor
  nodes.
- `http://127.0.0.1:8000/docs` provides interactive OpenAPI documentation.

The planning endpoint returns `not_configured` for each search agent and
`unavailable` for its budget estimate until real provider adapters are added.
That is expected for this phase, not sample or live travel data.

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

The API reads `TRIPPILOT_CORS_ORIGINS` from its environment; local defaults
allow the two common localhost origins on port 3000. The frontend reads
`NEXT_PUBLIC_API_BASE_URL` and defaults to `http://127.0.0.1:8000`.

## Security and data handling

- Never put credentials or real API keys in source control.
- `.env.example` contains local-development settings only.
- The Phase 3 API validates and processes trip requests in memory; it does not
  persist them.
- Never send raw payment-card data to this application.
- No payment or booking action may happen without explicit user approval.

## Current limitations

- Provider search nodes return `not_configured`; they do not invent results.
- Budget estimates remain unavailable until real provider prices are connected.
- Maps, itinerary generation, authentication, persistence, and booking are
  future phases.
- Docker, CI, deployment, and portfolio documentation are also future phases.
