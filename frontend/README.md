# TripPilot AI frontend

The Next.js application provides the trip-planning form, workflow results,
Google/GitHub sign-in controls, saved-trip history, and the Stripe test-checkout
demo. It communicates with the FastAPI service; see the repository
[README](../README.md) for the full setup, API, security, and Docker instructions.

For local development, start the backend first, then run these commands from
this directory:

```powershell
Copy-Item ..\.env.example .env.local
npm.cmd ci
npm.cmd run dev
```

Open `http://localhost:3000`. Keep `NEXT_PUBLIC_API_BASE_URL` set to
`http://localhost:8000` for the local API and cookie-based sign-in.
