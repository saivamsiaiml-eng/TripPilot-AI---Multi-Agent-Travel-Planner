# TripPilot AI web app

This Next.js app contains the TripPilot AI trip-request form. In Phase 2, the
form validates input with the local FastAPI service; it does not search for or
book travel.

From this directory, copy the sample settings and start the development server:

```powershell
Copy-Item ..\.env.example .env.local
npm.cmd run dev
```

The API must also be running. See the repository's root README for backend
setup, test, and run commands.
