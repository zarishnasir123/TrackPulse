# TrackPulse frontend

This is the web app of TrackPulse. Customers, riders and dispatchers all use it. It is a React app written in TypeScript. It talks to the Django backend over HTTP and gets live updates over WebSockets.

For the whole project, start with the main [README](../README.md).

## Run it

You need Node.js 22.12 or newer, and the backend running on port 8000 (see [docs/setup.md](../docs/setup.md)).

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. Vite passes `/api` and `/ws` on to Django, so the browser only ever talks to one address.

Use `127.0.0.1` and not `localhost`. On Windows, `localhost` tries IPv6 first, and every request becomes slower.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Starts the app with hot reload |
| `npm run build` | Checks the types and builds the app into `dist/` |
| `npm test` | Unit and component tests with Vitest (no backend needed) |
| `npm run test:e2e` | End-to-end tests with Playwright against the full running system |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript check only |

The scripts start every tool with `node node_modules/...`. The project folder has an `&` in its name, and that breaks npm's usual shortcuts on Windows.

## Settings in `.env.local`

Everything in this file ends up in the browser, so nothing secret goes in here.

| Variable | What it is for |
|---|---|
| `TRACKPULSE_BACKEND_URL` | Where Vite sends `/api` and `/ws` (default `http://127.0.0.1:8000`) |
| `VITE_API_BASE_URL`, `VITE_WS_BASE_URL` | Only needed if the API runs on another address than the page |
| `VITE_MAP_STANDARD_STYLE_URL`, `VITE_MAP_SATELLITE_STYLE_URL`, `VITE_MAP_DARK_STYLE_URL` | Map styles. Empty means the built-in ones |
| `VITE_ROUTING_PROVIDER`, `VITE_OSRM_URL` | Where routes come from. `trackpulse` means the Django backend |
| `VITE_GEOCODER_URL` | Address search (Photon). Empty turns the search off |
| `VITE_MAP_CENTER`, `VITE_SERVICE_AREA_BBOX` | Where the map starts, and the area used for address search |
| `VITE_DEMO_MODE` | `true` shows riders a GPS simulator for demos |
| `VITE_GPS_INTERVAL_MS`, `VITE_GEOLOCATION_TIMEOUT_MS` | How often a rider sends GPS, and how long to wait for a position |

## Folders

```
src/
  app/          providers and the query client
  routes/       the router, guards per role, the menu
  components/   shared UI pieces, the page layout, charts
  features/     one folder per topic: auth, orders, delivery, tracking, rider, dispatch,
                fleet, analytics, notifications, map, places, routing
  services/     API client, WebSocket client, settings
  stores/       small Zustand stores (session, GPS, theme)
  hooks/ lib/ types/ utils/ styles/ test/
e2e/            Playwright tests
```

## How some parts work

- **Signing in.** The access token is kept only in memory, never in local storage. After a reload the app gets a new one with the refresh cookie.
- **Data.** Data from the server is handled by TanStack Query. Small app state (session, GPS, theme) lives in Zustand.
- **Live updates.** There is one WebSocket per channel. Before connecting, the app asks for a one-time ticket, so a token never appears in a URL.
- **Maps.** MapLibre with three map types: standard (OpenFreeMap), dark (our own style on the same map data) and satellite (Stadia Maps, which works without a key only on your own computer).
- **Rider GPS.** The rider's phone sends a position every 3 seconds. In demo mode a simulator drives along real roads instead. Both take the same way through the backend.
- **Customer location.** It is read once, only after the customer clicks the button, and it is never tracked.
