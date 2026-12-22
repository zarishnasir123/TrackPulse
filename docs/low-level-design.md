# Low-level design

This page goes one level deeper than the [high-level design](high-level-design.md). It shows the Django apps, the main tables, the statuses, the Kafka events, the dispatch rules, live tracking, login and the API.

## 1. Django apps

| App | What is inside |
|---|---|
| `accounts` | Users with a role (customer, rider, dispatcher, admin), rider profiles, login sessions, refresh tokens, rate limits, an audit log |
| `orders` | Orders, deliveries and their status rules, delivery steps, handover codes, reported problems and returns |
| `dispatch` | Dispatch jobs, the rider search, reservations, offers, escalation, the dispatcher's API |
| `tracking` | Rider GPS, the geofence, the road network and routes, the rider's API |
| `events` | Kafka event types, the outbox, the publisher, the consumers, dead letters and replay |
| `live` | WebSockets and their one-time tickets |
| `notifications` | In-app notifications |
| `analytics` | Daily numbers for the dashboard |
| `core` | Health check, API docs, shared helpers, demo data |

## 2. Main tables

```mermaid
erDiagram
    User ||--o| RiderProfile : "is a rider"
    User ||--o{ Order : "places"
    Order ||--|| Delivery : "has"
    RiderProfile ||--o{ Delivery : "drives"
    Delivery ||--o{ DeliveryStatusHistory : "every change"
    Delivery ||--o{ DispatchJob : "searches"
    DispatchJob ||--o{ DispatchAttempt : "each search"
    DispatchJob ||--o{ RiderReservation : "holds a rider"
    RiderReservation ||--o| DeliveryOffer : "offer"
    Delivery ||--o{ DeliveryVerification : "handover codes"
    Delivery ||--o{ DeliveryException : "problems"
    RiderProfile ||--o{ RiderLocation : "GPS samples"
    RiderProfile ||--o| LatestRiderLocation : "newest position"
    Order ||--o| DeliveryTracking : "what the customer sees"
    User ||--o{ Notification : "receives"
```

Separate tables without links: `OutboxEvent` (events waiting for Kafka), `ProcessedEvent` (events a consumer already handled), `ConsumerFailure` (events that failed), `DailyAnalytics` (numbers per day).

Rules the database enforces itself, so that no bug in the code can break them:

- A rider has at most one active delivery.
- A rider has at most one active reservation, and a job has at most one active reservation.
- Statuses, coordinates and GPS accuracy must be valid values (check constraints).
- A consumer group handles each event at most once (unique group and event ID).
- A rider has at most one GPS sample per timestamp.

## 3. Delivery statuses

```mermaid
stateDiagram-v2
    [*] --> PLACED: customer orders
    PLACED --> ASSIGNED: rider accepts the offer
    ASSIGNED --> EN_ROUTE_TO_PICKUP
    EN_ROUTE_TO_PICKUP --> ARRIVED_AT_PICKUP: within 100 m
    ARRIVED_AT_PICKUP --> PICKED_UP
    PICKED_UP --> IN_TRANSIT
    IN_TRANSIT --> ARRIVED_AT_DROPOFF: within 100 m
    ARRIVED_AT_DROPOFF --> DELIVERED: correct handover code
    PLACED --> CANCELLED: customer cancels
    ASSIGNED --> CANCELLED: before pickup only
    ASSIGNED --> DELIVERY_EXCEPTION: rider reports a problem
    IN_TRANSIT --> DELIVERY_EXCEPTION: rider reports a problem
    DELIVERY_EXCEPTION --> PLACED: dispatcher, another rider
    DELIVERY_EXCEPTION --> IN_TRANSIT: dispatcher, continue
    DELIVERY_EXCEPTION --> RETURN_REQUIRED: dispatcher, bring it back
    RETURN_REQUIRED --> RETURNING
    RETURNING --> RETURNED: at the pickup
    DELIVERED --> [*]
    CANCELLED --> [*]
    RETURNED --> [*]
```

The diagram shows one example for the problem and cancel arrows. The full rules:

- **Forward steps** are made only by the rider who has the delivery, one step at a time.
- **Arriving** at the pickup or the drop-off needs a GPS reading within 100 m, at most 30 seconds old, with an accuracy of 50 m or better.
- **Cancel:** only the customer, and only before the pickup.
- **A problem** can be reported from any active step. The reasons are a breakdown (which also sets the rider offline), customer not there, unsafe place, damaged parcel, pickup not possible, or other. Only one problem can be open at a time.
- **The dispatcher's choice:** before the pickup, find another rider or let the same one continue. After the pickup, continue or bring the parcel back. "Continue" goes back to the step before the problem; if that was an "arrived" step, it goes one step back so the geofence is checked again.
- Every change is written to `DeliveryStatusHistory`, with who made it and where.

## 4. Dispatch

A dispatch job is created together with the order, in the same transaction, with a deadline of 2 minutes.

| Job status | Meaning |
|---|---|
| `PENDING` | Waiting for a worker |
| `SEARCHING` | A worker is searching right now |
| `WAITING_FOR_RESPONSE` | A rider has an offer |
| `RETRY_SCHEDULED` | Nobody found; try again in 15 seconds |
| `CANDIDATE_READY` | A rider was found, but offers are turned off |
| `ASSIGNED` | A rider accepted |
| `ESCALATED` | The deadline passed, or the place is outside the service area; a dispatcher has to look |
| `CANCELLED` | The order was cancelled |

What the dispatch worker does for each due job:

1. **Claim it.** Take the job with a row lock (`select_for_update(skip_locked=True)`) and a 60-second lease, so two workers never search for the same job. A crashed worker's job is picked up again when the lease ends.
2. **Find free riders.** Online, available, and with a GPS position no older than 15 seconds. Riders who already said no to this job, or let its offer expire, are left out.
3. **Shortlist.** Take the 10 nearest by straight-line distance.
4. **Search in rings.** Calculate the road route for each of them. Look at the 3 km ring first, then 6 km, then 10 km. The first ring with a reachable rider wins.
5. **Rank.** Shortest drive time first, then shortest distance, then the lower rider ID (so the result is always the same).
6. **Reserve and offer.** The best rider is set to `RESERVED` for 30 seconds (never past the job's deadline), and gets an offer. An `assignment.offered` event goes out.
7. **Answer.** Accept: the delivery becomes `ASSIGNED`, the rider `BUSY`, and a `delivery.assigned` event goes out. Reject: the rider is free again at once. No answer: the offer expiry worker frees the rider when the 30 seconds are over. Either way, the job is searched again without that rider.
8. **Give up.** At the deadline the job becomes `ESCALATED`, and a `dispatch.escalated` event tells the dispatchers.

A dispatcher can press **Search again** on an escalated job. A reason is required. The job gets a new deadline, and the reason is saved as a `DispatchIntervention`.

| Setting | Default |
|---|---|
| `TRACKPULSE_SEARCH_RADII_KM` | 3, 6, 10 |
| `TRACKPULSE_GPS_FRESHNESS_SECONDS` | 15 |
| `TRACKPULSE_MAX_SHORTLISTED_RIDERS` | 10 |
| `TRACKPULSE_RIDER_RESERVATION_SECONDS` | 30 |
| `TRACKPULSE_DISPATCH_DEADLINE_SECONDS` | 120 |
| `TRACKPULSE_DISPATCH_RETRY_SECONDS` | 15 |
| `TRACKPULSE_ENABLE_DISPATCH_OFFERS` | off (turn it on in `.env`) |

## 5. Routes and the road network

- `prepare_road_graph` downloads the drivable streets of the service area from OpenStreetMap with OSMnx, adds a speed for every road type (25 km/h if unknown) and a travel time for every street, and saves it as `backend/.data/road-network.graphml`.
- The service area is a place name (`Gujranwala, Punjab, Pakistan`) or a box `west,south,east,north` of at most 3,000 km².
- At run time only that file is read, and it stays in memory.
- A route: both points must be inside the service area and within 1 km of a road. Then Dijkstra's algorithm finds the fastest path. The answer has the distance, the drive time and the line for the map.
- Endpoint: `POST /api/routes/preview/` for every signed-in user.

## 6. Handover code (proof of delivery)

1. At `ARRIVED_AT_DROPOFF` the customer asks for a code. The server makes a random 6-digit number.
2. The server stores only a keyed hash of it (HMAC-SHA256 with `TRACKPULSE_POD_SECRET`). The customer sees the number once. A new code cancels the old one.
3. The rider types the code. The server checks that it is not expired (5 minutes), that the rider is within the drop-off geofence, and compares the hash in constant time.
4. After 5 wrong tries the code is locked. A customer can make at most 3 codes in 15 minutes.

## 7. Kafka events

Every event has the same envelope: `event_id`, `event_type`, `event_version`, `occurred_at`, `aggregate_type`, `aggregate_id`, `source` and a small `payload`. The payload holds IDs, never addresses or names.

| Event | Topic | Key | Read by |
|---|---|---|---|
| `order.created` | `order-events` | order ID | notifications, analytics, tracking |
| `order.cancelled` | `order-events` | order ID | analytics, tracking |
| `assignment.offered` | `dispatch-events` | delivery ID | notifications (to the rider) |
| `dispatch.escalated` | `dispatch-events` | delivery ID | notifications (to the dispatchers) |
| `delivery.assigned` | `delivery-events` | delivery ID | notifications, analytics, tracking |
| `delivery.picked_up` | `delivery-events` | delivery ID | notifications, tracking |
| `delivery.delivered` | `delivery-events` | delivery ID | notifications, analytics, tracking |
| `rider.location.updated` | `location-events` | rider ID | tracking |

The key decides the partition, so all events of one order, delivery or rider stay in order.

Topics: 3 partitions each, replication factor 3, at least 2 copies in sync for a write. The producer waits until all in-sync copies have the event (`acks=all`) and uses Kafka's idempotent producer, so a retry inside the producer cannot write the same message twice. Each consumer group has a dead-letter topic with 1 partition: `tracking-dlq`, `notifications-dlq`, `analytics-dlq`.

### The outbox publisher

1. A service saves its data and the event in **one transaction**. The event goes into the `OutboxEvent` table as `PENDING`.
2. `run_outbox_publisher` claims a batch of due events with `skip_locked`, a claim token and a 30-second lease.
3. It sends them to Kafka and waits for Kafka to confirm. Then they become `PUBLISHED`.
4. If sending fails, the event is tried again later. The wait starts at 5 seconds and doubles each time (at most 5 minutes), plus a little randomness so that many events don't retry at the same moment. After 5 failed tries it becomes `FAILED`. An admin can try it again from the Django admin, with a reason.
5. An event is held back while an older event with the same key is not out yet. So the order per key survives retries.
6. If a publisher crashes, its lease runs out and another publisher takes the events over. Several publishers can run at the same time.

### The consumers

| Group | Topics | What it does |
|---|---|---|
| `trackpulse-tracking-v1` | orders, deliveries, locations | Keeps `DeliveryTracking` up to date, stores rider positions, pushes them to open pages |
| `trackpulse-notifications-v1` | orders, dispatch, deliveries | Creates in-app notifications for the customer, the rider or the dispatchers |
| `trackpulse-analytics-v1` | orders, deliveries | Counts orders, cancellations, assignments and completed deliveries per day |

How a consumer stays correct:

- **Commit after work.** The Kafka offset is saved only after the handler has finished. A crash means the event comes again, never that it is lost.
- **Idempotency.** The handler's database work and a `ProcessedEvent` row (group + event ID) are saved in one transaction. An event that comes again finds its row and is skipped.
- **Retries, then a dead letter.** A failing event is tried again after 5 and 10 seconds. Then it goes to the group's dead-letter topic, and a `ConsumerFailure` row keeps the details. A database outage does not count as a try. A message that is not a valid event goes to the dead-letter topic at once.
- **Replay.** An admin can replay a dead event from the Django admin. It runs the handler again for that one group only.
- **GPS is different.** `rider.location.updated` skips the outbox and the `ProcessedEvent` table, because there are too many and they are soon out of date. The handler itself throws away readings that are older than the one it already has.

## 8. Live tracking

The way of one GPS reading:

1. The rider's app sends `POST /api/riders/me/location/` every 3 seconds, with the coordinates, the accuracy and the time.
2. Django checks the values (a reading from more than 5 minutes ago, or from the future, is refused) and sends it straight to `location-events`. It answers `202` once Kafka has it, or `503` if Kafka is down.
3. The tracking consumer runs a small Lua script in Redis: store the reading in the hash `rider:<id>:location` only if it is newer than the one there. The hash expires after 60 seconds without a new reading.
4. Every 30 seconds one reading also goes to PostgreSQL (`RiderLocation` and `LatestRiderLocation`).
5. The consumer pushes the position through the Channels layer to every open page that may see it.

The WebSocket channels:

| Channel | Who may open it | What it sends |
|---|---|---|
| `/ws/updates/` | everybody who is signed in | new notifications; for staff, hints that numbers changed |
| `/ws/tracking/<delivery>/` | the customer of that delivery | the rider's position, only between assignment and the end |
| `/ws/fleet/` | dispatchers and admins | all riders with their positions |

Opening a channel:

1. The page asks for a ticket: `POST /api/live/updates/ticket/`, `/api/live/fleet/ticket/` or `/api/live/deliveries/<id>/ticket/`.
2. The server stores only a hash of the ticket in Redis, together with the session and the path. It is valid for 30 seconds and for one use.
3. The page opens `/ws/.../?ticket=...`. The server takes the ticket out of Redis in one step (`GETDEL`), so it can never be used twice.
4. The server sends a snapshot of the current state, and then a fresh one every 15 seconds, each time with a new permission check.

## 9. Login and security

| Piece | How it works |
|---|---|
| Register | Only customers can register themselves. Riders and dispatchers are created by an admin. |
| Access token | A JWT that lives 15 minutes, sent as `Authorization: Bearer ...`. The app keeps it only in memory. |
| Refresh token | Lives 7 days, in the HttpOnly cookie `trackpulse_refresh` (`SameSite=Lax`), which is only sent to `/api/auth/refresh/`. Each use gives a new one. Using an old one again ends the whole session and is written to the audit log. |
| Passwords | Django's password checks: at least 8 characters, not too common, not only numbers, not too close to the username. |
| Sessions | Every login is a session. A user can see their devices and end one or all of them. A new password ends all sessions. |
| CSRF | `GET /api/auth/csrf/` gives a token. Every request that changes something sends it as `X-CSRFToken`. |
| Rate limits | Per IP address: 10 logins and 30 refreshes per minute, 5 registrations per 5 minutes. |
| Roles | Every view says which roles may use it. The frontend hides pages too, but the server always checks again. |

## 10. API overview

All answers are JSON. Errors look like `{"error": {"code": "...", "message": "...", "fields": {...}}}`. The full list with every field is in Swagger at `/api/docs/`.

| Area | Main endpoints |
|---|---|
| Account | `POST /api/auth/register/`, `login/`, `refresh/`, `logout/`, `logout-all/`, `change-password/`; `GET /api/auth/me/`, `sessions/`, `csrf/` |
| Customer | `GET`, `POST /api/orders/`; `GET /api/orders/summary/`, `/api/orders/<id>/`; `POST /api/customer/deliveries/<id>/cancel/`, `.../verification/generate/` |
| Rider | `GET`, `PATCH /api/riders/me/`; `POST /api/riders/me/go-online/`, `go-offline/`, `location/`; `GET /api/riders/me/performance/`; `GET /api/riders/offers/active/`; `POST /api/riders/offers/<id>/accept/`, `reject/` |
| Rider steps | `GET /api/rider/deliveries/active/`; `POST /api/rider/deliveries/<id>/<step>/` with the steps `start-pickup`, `arrive-pickup`, `confirm-pickup`, `start-transit`, `arrive-dropoff`, `complete`, `report-exception`, `start-return`, `confirm-return` |
| Dispatcher | `GET /api/dispatch/orders/`, `riders/`, `jobs/`, `jobs/<id>/attempts/`, `activity/`; `POST /api/dispatch/jobs/<id>/retry/`; `GET /api/dispatcher/delivery-exceptions/`; `POST .../exceptions/<id>/resolve/` |
| Analytics | `GET /api/analytics/overview/`, `daily/`, `riders/`, `activity/` |
| Everybody | `GET /api/notifications/`, `unread-count/`; `POST /api/routes/preview/`; `POST /api/live/.../ticket/` |

## 11. Commands

| Command | What it does |
|---|---|
| `runserver` | The API and the WebSockets |
| `run_outbox_publisher` | Sends saved events to Kafka. Several can run at once. |
| `run_dispatch_worker` | Works on due dispatch jobs |
| `run_offer_expiry_worker` | Ends unanswered offers and frees their riders |
| `run_event_consumer --group <name>` | One member of a consumer group. Start it twice to have two members. |
| `prepare_road_graph` | Downloads and saves the road network |
| `seed_demo_data` | Four weeks of demo history and 19 demo accounts (development only, runs once) |
| `simulate_rider` | Plays a rider's phone from the terminal: signs in, goes online and sends GPS |
| `benchmark_routing` | Measures how fast one route is calculated |

## 12. Frontend

| Role | Pages |
|---|---|
| Everybody | sign in, register (customers), notifications, profile (password, devices, theme) |
| Customer | overview, new order, active orders, history, order details, live tracking |
| Rider | today (online and GPS), current delivery, offers, history, performance |
| Dispatcher | command center, live fleet, dispatch queue, problems, orders, riders, analytics |

- **Server data** is in TanStack Query (fresh for 15 seconds; reading is tried again up to 2 times, an action never). **Small app state** is in four Zustand stores: interface, session, map type and GPS.
- **The API client** keeps the access token in memory, adds the CSRF token, and on a `401` renews the token once and repeats the request. Only one renewal runs at a time, also across tabs (Web Locks).
- **The live client** keeps one WebSocket per channel, gets a new ticket for every attempt, waits 1 to 30 seconds (with some randomness) before it reconnects, and treats a channel as dead after three missed refreshes. Live messages only mark data as old; the lists are then loaded again from the API.
- **Maps** use MapLibre. A rider marker glides between real positions and turns grey when the position is old. The dispatcher's map groups riders into clusters. Follow mode keeps the rider in the middle.
- **Rider GPS** comes from the phone (`watchPosition`) or, in demo mode, from a simulator that drives the real road route at 30, 60 or 120 km/h.

## 13. Tests

| Where | Tool | Count | What they cover |
|---|---|---|---|
| Backend | Django test runner | 481 | models, services, API, Kafka, Redis, WebSockets, race tests |
| Frontend | Vitest and Testing Library | 125 | components, hooks, the API client, the live client, maps |
| Whole system | Playwright | 21 | full deliveries, failures, maps, registration |

- The backend test runner swaps three things for every test: Redis for FakeRedis (which runs the real Lua script), the GPS producer for a loopback that hands readings straight to the tracking consumer, and the Channels layer for an in-memory one. The Kafka code is tested against the mock cluster that is built into the Kafka client library, so no real broker is needed.
- **Race tests** (31 of them) use `TransactionTestCase`, real threads and a barrier: two workers, two riders or two requests try the same thing at the same moment, and the test checks that only one wins. They need PostgreSQL.
- The end-to-end tests sign in five people (two customers, two riders, a dispatcher) and drive real deliveries through Django, Kafka, Redis, PostgreSQL and every worker. Only the outside map and address services are replaced.
