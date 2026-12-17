# TripPilot AI

TripPilot AI is a planned AI-assisted travel planner that will compare trip
options, build a personalized itinerary, and help travelers stay within budget.

## Project status

Phase 1: repository and development-environment setup.

## Planned architecture

- **Web app:** Next.js, React, TypeScript, and Tailwind CSS.
- **API:** FastAPI provides typed HTTP endpoints and streams planning progress.
- **Agent workflow:** LangGraph coordinates flight, accommodation, and activity
  search, then asks a budget agent to check and refine the combined plan.
- **Persistence and caching:** PostgreSQL stores users and trips; Redis supports
  caching and short-lived workflow state.
- **External services:** Provider adapters isolate flight, hotel, activity, and
  payment integrations from the planning workflow.
- **Booking safety:** Prices are revalidated before checkout. Booking and
  payment actions require explicit user approval; development uses test modes.

Provider selection and integrations will be added in later phases after checking
current availability, access requirements, pricing, and sandbox support.

## Development principles

- Secrets belong in local environment variables, never in source control.
- Live provider results must be distinguishable from simulated or sample data.
- External calls need timeouts, bounded retries, and clear error reporting.
- No payment or booking is made without explicit user confirmation.
