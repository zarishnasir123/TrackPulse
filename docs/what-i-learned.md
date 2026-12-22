# What I learned building TrackPulse

TrackPulse is my third backend project, after a bookmark manager and a bug tracker. I built it in phases, from the requirements to the last test. Each phase taught me something new. These notes keep it short: the idea, why it matters, and where it shows up in the project.

## 1. Plan before code

- I started with a requirements document (SRS), then the architecture, the database design and the API design.
- I kept it a **modular monolith**: one Django project split into apps (`accounts`, `orders`, `dispatch`, `tracking`, `events`, `live`, `notifications`, `analytics`). One thing to run, but each app has a clear job.
- **PostgreSQL is the source of truth.** Kafka only spreads the news. This one rule made many later decisions easy.

## 2. Django without Django REST Framework

- Plain Django views that return JSON. Django forms check the input.
- Every error has the same shape: `{"error": {"code", "message", "fields"}}`. The frontend can show any error the same way.
- Views stay thin. The business rules live in service functions, so the API, the workers and the tests all use the same code.
- The API is described in an OpenAPI file and shown in Swagger at `/api/docs/`.

## 3. Login and security

- **Access token:** a JWT that lives 15 minutes. The browser keeps it only in memory.
- **Refresh token:** lives 7 days, in an HttpOnly cookie that JavaScript cannot read. Every use gives a new one. If an old one is used again, someone probably stole it, so the whole session ends.
- **CSRF token** on every request that changes something.
- **Rate limits** per IP address for login, refresh and register.
- **Roles:** customer, rider, dispatcher, admin. Every view checks the role.

## 4. PostgreSQL and race conditions

- Two dispatch workers must never offer the same rider at the same time. A rider must never have two active offers.
- I learned to let the database enforce this: **partial unique indexes** (for example "only one active reservation per rider"), **check constraints** for valid statuses and coordinates, and **row locks** (`select_for_update`, with `skip_locked` for workers that share a queue).
- I proved it with **race tests**: real threads that try to do the same thing at once, and only one may win.

## 5. Maps, roads and distances

- The streets of the city come from OpenStreetMap, downloaded once with **OSMnx** and saved as a file.
- Routes and drive times are calculated on that road network, not as a straight line.
- A quick straight-line distance (haversine) filters riders first; the slower road route only runs for the few that are left.
- A **geofence**: "I am at the pickup" only works within 100 metres of the pickup.

## 6. The dispatch engine

- Placing an order creates a dispatch job in the same transaction, so no order is ever forgotten.
- A worker looks for free riders in rings of **3, 6 and 10 km**, ranks them by real drive time, **reserves** the best one and sends an **offer** with a countdown.
- No answer, or a "no": the rider is freed and the next one is asked. Nobody at all: the job is retried, and after the deadline it goes to a dispatcher.
- A dispatcher can see every search of a job and start it again.

## 7. The delivery lifecycle

- A delivery is a **state machine**: `PLACED`, `ASSIGNED`, `EN_ROUTE_TO_PICKUP`, `ARRIVED_AT_PICKUP`, `PICKED_UP`, `IN_TRANSIT`, `ARRIVED_AT_DROPOFF`, `DELIVERED`. Side paths lead to `CANCELLED`, or through a problem to `RETURNED`.
- Every change is checked (who may do it, from which status) and written to a history table.
- The handover needs a **6-digit code** that only the customer has. The server stores only a keyed hash of it, the code expires after 5 minutes, and it locks after 5 wrong tries. That is the proof of delivery.
- Riders can report a problem (breakdown, customer not there, damaged parcel and so on). The dispatcher decides: find another rider, let the same rider continue, or bring the parcel back to the pickup. Only the customer can cancel, and only before the pickup.

## 8. Kafka (the biggest part)

- I ran **3 brokers** in KRaft mode on my laptop. Topics have 3 partitions, **replication factor 3** and **min in-sync replicas 2**, so one broker can die without losing a write.
- Four topics: `order-events`, `dispatch-events`, `delivery-events`, `location-events`. The **message key** (order, delivery or rider ID) keeps the events of one thing in order.
- **The dual-write problem:** you cannot save to PostgreSQL and send to Kafka in one atomic step. The answer is the **transactional outbox**: save the event in the same transaction as the data, and let a worker send it later.
- The outbox publisher claims events with a **lease**, retries with **backoff**, marks an event FAILED after 5 tries, and an admin can retry it. Two publishers can run side by side without sending an event twice by mistake.
- **Consumers and consumer groups:** each group gets every event; inside a group, the partitions are shared. Offsets are committed only after the work is done.
- **Duplicates happen.** I saw one event arrive 4 times after timeouts. So each consumer writes "I handled this event" in the same transaction as its work (**idempotency**).
- **Retries and a dead-letter topic (DLQ):** a failing event is tried again after 5 and 10 seconds, then parked in the group's DLQ. An admin can replay it.
- **GPS skips the outbox.** Positions are many and soon out of date, so they go straight to Kafka.
- Measured on a real cluster: two full deliveries through three consumers in 1.2 seconds; with one broker down everything still worked.
- **Kafka on Windows:** Kafka cannot delete or rename files that Windows has open. Deleting a topic crashed all three brokers. So on Windows I turned off retention and log cleaning.

## 9. Redis and live GPS

- The newest position of each rider lives in **Redis**, as one small hash per rider that expires if no new reading comes.
- A tiny **Lua script** stores a reading only if it is newer than the one already there. Redis runs the script in one step, so two consumers cannot mix up the order.
- Only one sample every 30 seconds goes to PostgreSQL. 100 readings became 10 rows instead of 300.
- From the rider's phone to the customer's screen took **216 ms** (median) on my machine.
- A trap I hit: the Redis client had a default timeout of 5 seconds, exactly as long as the WebSocket layer waits for messages. Quiet pages kept disconnecting until I raised it.

## 10. WebSockets with Django Channels

- Three live channels: `/ws/updates/` (everyone: notifications), `/ws/tracking/<delivery>/` (the customer of that delivery), `/ws/fleet/` (dispatchers: all riders).
- A browser cannot send a header with a WebSocket, and a token in the URL can end up in logs. So the page first gets a **one-time ticket** over HTTP. The ticket works once, for one path, for a few seconds.
- Every connection starts with a **snapshot** of the current state, and gets a fresh one every 15 seconds with a new permission check. That one idea handles lost messages, ended sessions and finished deliveries.

## 11. Notifications and analytics

- Two more Kafka consumers: one creates in-app notifications, one keeps daily numbers for the dispatcher's dashboard.
- Numbers are stored as sums and counts, never as averages of averages.

## 12. The React frontend

- React, TypeScript, Vite and Tailwind. **TanStack Query** for server data, **Zustand** for small app state.
- **MapLibre** maps with three types: standard, satellite and dark. Rider markers glide between positions instead of jumping, and the dispatcher's map groups riders into clusters.
- A **GPS simulator** for demos that drives along real roads, clearly marked as simulated.
- The customer's own location is read once, only after a click, and never tracked.

## 13. Testing

- 481 backend tests: unit tests, API tests and race tests with real threads.
- About 125 frontend tests with Vitest.
- 21 end-to-end tests with Playwright that drive five signed-in people through the real system: Django, Kafka, Redis, PostgreSQL and all workers.
- Failure tests with real processes: kill a broker, stop a consumer, stop Kafka, and check that nothing is lost.

## 14. Getting it online (and why it is not)

- I measured the memory of every process. The whole stack needs about **4 GB**: three Kafka brokers, and the road network (about 450 MB) loaded in two processes.
- I split the settings into development and production, wrote server configs, and tested a demo through a reverse proxy (Caddy) and a Cloudflare tunnel. I learned how HTTPS ends at a proxy, how the app knows the real visitor IP behind it, and why `ALLOWED_HOSTS` and CSRF origins matter.
- Free hosting with that much memory needed a credit card, so I kept the project local and took that work out again. The README shows it with screenshots instead.

## Questions this project helps me answer

- Why not send to Kafka directly from the view? *(the dual-write problem and the outbox)*
- What if a consumer gets the same event twice? *(idempotency table, handled in the same transaction)*
- How do you stop two workers from taking the same rider? *(row locks with `skip_locked`, partial unique indexes)*
- What happens when a broker dies? *(replication factor 3, min in-sync replicas 2)*
- Why one-time WebSocket tickets? *(no token in a URL, permission checked on every connect)*
- Why is GPS not in the outbox? *(high volume, short value, the next reading replaces it)*
- How do you get the real client IP behind a proxy? *(trust only the header your own proxy sets)*
