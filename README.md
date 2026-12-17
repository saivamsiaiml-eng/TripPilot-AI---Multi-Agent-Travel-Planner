# TripPilot AI

TripPilot AI is an AI-assisted travel planner in development. Its goal is to
help travelers compare trip options, build a personalized itinerary, and stay
within a budget.

## Project status

**Phase 2: frontend and backend foundation.** The web form and API validate trip
details locally. Search, persistence, agent orchestration, maps, and booking are
not implemented yet. No live travel searches or bookings are performed.

## Architecture

```text
Browser (Next.js / React / TypeScript / Tailwind)
            | HTTP + JSON
            v
FastAPI (validation, API documentation, CORS)
            |
            +-- Later: LangGraph supervisor
            |       +-- Flight search agent
            |       +-- Accommodation search agent
            |       +-- Activity search agent
            |       +-- Budget optimization agent
            |
            +-- Later: PostgreSQL (users and saved trips)
            +-- Later: Redis (caching and workflow state)
            +-- Later: approval-gated test payment / booking workflow
```

External travel and payment providers will be isolated behind adapters. We will
check availability, access requirements, pricing, and sandbox support before
selecting providers. Prices must be revalidated and users must explicitly
approve a booking or payment action.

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
- The Phase 2 API validates request data but does not store it.
- Never send raw payment-card data to this application.
- No payment or booking action may happen without explicit user approval.

## Current limitations

- Trip requests are validated but not saved.
- Travel-provider search, maps, itinerary generation, authentication, and
  booking are future phases.
- Docker, CI, deployment, and portfolio documentation are also future phases.
