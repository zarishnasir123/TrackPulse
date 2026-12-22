# TrackPulse

A real-time delivery and fleet tracking platform. A customer places an order, the system finds a nearby rider by itself, and everyone follows the delivery live on a map.

Built with **Django, PostgreSQL, Kafka, Redis, Django Channels (WebSockets) and React**.

![Customer following the rider live](docs/screenshots/01-hero-live-tracking.jpg)

## What it does

- **Customers** place an order with a pickup and a drop-off, follow the rider live on the map, and hand over a 6-digit code at the door.
- **Riders** go online, get offers with a countdown, and are guided step by step from the pickup to the drop-off.
- **Dispatchers** see every rider and order on a live map, check how each rider search went, handle reported problems, and read the daily numbers.

## What is interesting under the hood

- **Event-driven with Kafka.** Three brokers, four topics, a transactional outbox, consumers that are safe against duplicate events, and dead-letter topics with replay.
- **Automatic dispatch.** Searches free riders in rings of 3, 6 and 10 km, compares real drive times on the city's road network, reserves the best rider and sends an offer. No answer: the next rider. Nobody: a dispatcher steps in.
- **Live GPS.** Rider positions go through Kafka and Redis to the customer's map over WebSockets, in about 0.2 seconds on my machine.
- **Safe under load.** Database constraints and row locks make sure a rider never gets two orders at once. Race tests with real threads prove it.
- **Careful login.** Short-lived access token in memory, rotating refresh token in an HttpOnly cookie, CSRF protection, rate limits, roles, and one-time tickets for WebSockets.
- **Well tested.** 481 backend tests, 125 frontend tests, and 21 end-to-end tests that drive the whole running system.

## Screenshots

One real order from start to end. The rider's position comes from the GPS simulator in the rider app, which drives along real roads.

| 1. Order placed: the system asks the nearest free rider | 2. The rider gets an offer and has 30 seconds to answer |
|---|---|
| ![Order placed](docs/screenshots/02b-customer-searching-for-rider.jpg) | ![Offer with countdown](docs/screenshots/07-rider-offer.png) |
| **3. Too far: the server checks the rider's GPS (within 100 m)** | **4. At the door: a one-time handover code** |
| ![Too far from the pickup](docs/screenshots/09-rider-geofence.jpg) | ![Handover code](docs/screenshots/04-customer-handover-code.jpg) |
| **5. Delivered, with the time of every step** | **6. Dispatcher: every rider live on the map** |
| ![Delivered order](docs/screenshots/05b-customer-order-delivered.jpg) | ![Live fleet](docs/screenshots/14-dispatch-live-fleet.jpg) |

Behind the screens, orders, offers, the main delivery steps and the riders' GPS readings travel as events through Kafka. Every topic is stored on all three brokers, and each of the three consumer groups has its own dead-letter topic:

![Kafka topics in Kafka UI](docs/screenshots/23-kafka-ui-topics.png)

More screenshots (the customer overview, every rider step, the dispatcher's tools, the map styles and the API docs) are in [docs/screenshots](docs/screenshots/).

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.13, Django 5.2 (plain views, no Django REST Framework), PyJWT |
| Database | PostgreSQL 18 |
| Messaging | Apache Kafka 4.3 (3 brokers, KRaft), confluent-kafka |
| Real-time | Django Channels 4, Daphne, Redis (Memurai on Windows) |
| Maps and routes | OSMnx and NetworkX on OpenStreetMap data, MapLibre GL, OpenFreeMap, Photon address search |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, Zustand, ECharts |
| Testing | Django test runner, Vitest, Testing Library, Playwright |

## How it fits together

```mermaid
flowchart LR
    App["React app"] -->|"HTTP"| API["Django API"]
    App <-->|"WebSockets"| WS["Django Channels"]
    API --> PG[("PostgreSQL")]
    PG -->|"outbox"| Pub["Outbox publisher"]
    Pub --> K[("Kafka")]
    API -->|"rider GPS"| K
    K --> C["Consumers:<br/>tracking, notifications, analytics"]
    C --> PG
    C --> R[("Redis")]
    C --> WS
    D["Dispatch worker"] --> PG
```

- [High-level design](docs/high-level-design.md): the parts, one delivery from start to end, and why it is built this way.
- [Low-level design](docs/low-level-design.md): the apps, tables, statuses, Kafka events, dispatch rules, live tracking and the API.

## Run it on your computer

You need Python 3.13, Node.js 22, PostgreSQL, Redis (Memurai on Windows), Java and Kafka. The short version:

```powershell
# backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env        # then fill in your values
python manage.py migrate
python manage.py prepare_road_graph
python manage.py runserver

# frontend, in another terminal
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

The workers, the Kafka brokers and the demo data each need their own terminal. The full guide is in [docs/setup.md](docs/setup.md).

## Project structure

```
backend/
  accounts/        users, roles, login sessions, riders
  orders/          orders, deliveries, delivery steps, handover codes, problems
  dispatch/        dispatch jobs, rider search, reservations, offers
  tracking/        road network, routes, GPS readings, live positions
  events/          Kafka events, outbox, publisher, consumers, dead letters
  live/            WebSockets and one-time tickets
  notifications/   in-app notifications
  analytics/       daily numbers for the dashboard
  core/            shared helpers, API docs, demo data
  config/          settings, URLs, ASGI
frontend/          React app (see frontend/README.md)
docs/              design documents and screenshots
```

## Tests

```powershell
cd backend
python manage.py test          # 481 tests, needs a database user that may create databases

cd frontend
npm test                       # 125 unit and component tests
npm run test:e2e               # 21 end-to-end tests, needs the whole system running
```

## What I learned

The short list: designing before coding, enforcing rules in PostgreSQL, the transactional outbox, idempotent Kafka consumers, dead-letter topics, Redis for live data, WebSockets with tickets, and testing failures with real processes. The long version, with the questions it helps me answer in interviews, is in [docs/what-i-learned.md](docs/what-i-learned.md).

## Limits

- **Not deployed online, because of paid hosting.** The whole system (PostgreSQL, Redis, three Kafka brokers, the web server and six background workers) needs about 4 GB of memory. Free hosting plans are much smaller, and the plans that are big enough cost money or need a credit card. So TrackPulse runs on my own computer, and the screenshots above show it working.
- Satellite maps work without a key only on your own computer.
- Drive times use typical road speeds, not live traffic.
- One city (Gujranwala). Places outside the service area are refused.
- No push notifications to a closed phone browser.

## Author

Zarish Nasir · [GitHub](https://github.com/zarishnasir123)
