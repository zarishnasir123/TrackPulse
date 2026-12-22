# High-level design

This page explains TrackPulse from far away: which parts exist, what each part does, and how a delivery moves through them. The details of each part are in the [low-level design](low-level-design.md).

## What the system does

TrackPulse is a delivery platform for one city (Gujranwala, Pakistan). Three kinds of people use it:

- A **customer** places an order with a pickup and a drop-off, and follows the rider live on a map.
- A **rider** goes online, gets an offer, accepts it, and drives the parcel from the pickup to the drop-off.
- A **dispatcher** watches all riders and orders, and steps in when something goes wrong.

The system finds a rider by itself. It looks for free riders near the pickup, asks the best one, and moves on to the next one if the rider says no or does not answer in time.

## The parts

```mermaid
flowchart LR
    Browser["React app<br/>(customer, rider, dispatcher)"]

    subgraph Django["Django project"]
        API["HTTP API<br/>/api"]
        WS["WebSockets<br/>(Django Channels) /ws"]
    end

    subgraph Workers["Background workers"]
        Publisher["Outbox publisher"]
        Dispatch["Dispatch worker"]
        Expiry["Offer expiry worker"]
        Consumers["Kafka consumers:<br/>tracking, notifications, analytics"]
    end

    PG[("PostgreSQL")]
    Redis[("Redis")]
    Kafka[("Kafka<br/>3 brokers")]

    Browser -->|"HTTP"| API
    Browser <-->|"live updates"| WS
    API --> PG
    API -->|"rider GPS"| Kafka
    PG -->|"outbox table"| Publisher
    Publisher --> Kafka
    Dispatch --> PG
    Expiry --> PG
    Kafka --> Consumers
    Consumers --> PG
    Consumers --> Redis
    Consumers -->|"push to pages"| WS
    WS --> Redis
```

| Part | What it does |
|---|---|
| React app | One web app for all three roles. Maps, forms, live screens. |
| Django HTTP API | All business rules: accounts, orders, dispatch, delivery steps. Plain Django views that return JSON (no Django REST Framework). |
| Django Channels | The WebSocket side of Django. It pushes live positions, notifications and changes to open pages. |
| PostgreSQL | The single source of truth. Every order, delivery, offer and event is stored here first. |
| Kafka (3 brokers) | Carries events between parts of the system: orders, dispatch, deliveries and rider GPS. |
| Outbox publisher | Reads new events from a PostgreSQL table and sends them to Kafka. |
| Dispatch worker | Finds riders for new orders and sends offers. |
| Offer expiry worker | Closes offers that nobody answered in time, so the next rider can be asked. |
| Kafka consumers | Three groups that react to events: live tracking, notifications, daily analytics. |
| Redis | Fast, short-lived data: the latest position of each rider, one-time WebSocket tickets, and the message bus of Channels. |
| Road network | The streets of the city from OpenStreetMap, saved once as a file. Used for routes, drive times and rider search. |

Outside services, all free: map tiles from OpenFreeMap, satellite pictures from Stadia Maps (only on your own computer without a key), and address search from Photon. The browser calls these directly.

## One delivery, start to end

```mermaid
sequenceDiagram
    actor Customer
    participant API as Django API
    participant DB as PostgreSQL
    participant DW as Dispatch worker
    actor Rider
    participant K as Kafka
    participant TC as Tracking consumer

    Customer->>API: Place order (pickup, drop-off)
    API->>DB: Save order, delivery, dispatch job and an event, in one transaction
    DW->>DB: Pick up the job, search riders near the pickup
    DW->>DB: Reserve the best rider, create an offer
    DB-->>Rider: Offer shows up (live), with a countdown
    Rider->>API: Accept
    API->>DB: Assign the delivery, save an event
    loop every 3 seconds while driving
        Rider->>API: GPS position
        API->>K: location event
        K->>TC: location event
        TC-->>Customer: New position on the map (WebSocket)
    end
    Rider->>API: Pickup, drive, arrive at drop-off
    Customer-->>Rider: Shows the 6-digit handover code
    Rider->>API: Enter the code, delivery complete
```

In words:

1. **Order.** The customer sends the pickup and drop-off. Django checks that both are inside the service area and that a road route exists. It saves the order, the delivery, a dispatch job and an `order.created` event in one database transaction.
2. **Event out.** The outbox publisher sends the saved event to Kafka. If Kafka is down, the event waits in the database and goes out later.
3. **Dispatch.** The dispatch worker searches free riders in rings of 3, 6 and 10 km around the pickup. It compares real drive times on the road network, reserves the best rider and sends an offer.
4. **Offer.** The rider has 30 seconds to answer. A "no" or no answer frees the rider, and the next one is asked. If nobody takes it within 2 minutes, the job goes to a dispatcher.
5. **Delivery.** The rider goes through clear steps: drive to pickup, arrive (only within 100 m of the pickup), pick up, drive, arrive at the drop-off. The customer shows a 6-digit code, and the rider enters it to finish.
6. **Live tracking.** The rider's app sends a GPS position every 3 seconds. It goes through Kafka to the tracking consumer, which keeps the newest position in Redis and pushes it to the customer's and the dispatcher's map.
7. **Side effects.** Other consumers create notifications and update the daily numbers on the dispatcher's dashboard.

## Why it is built this way

- **One Django project, split into apps.** A "modular monolith": easy to run and test, but each app has one clear job. No microservices.
- **PostgreSQL first, Kafka second.** Business rules and data live in PostgreSQL. Kafka only spreads the news of what already happened. So a Kafka outage never loses an order.
- **Transactional outbox.** Saving to the database and sending to Kafka cannot be done in one step. So the event is saved in the same transaction as the data, and a worker sends it afterwards.
- **Consumers that can see the same event twice.** Kafka may deliver an event more than once. Each consumer remembers which events it already handled.
- **GPS skips the outbox.** Positions come every 3 seconds and are soon out of date. They go straight to Kafka. Losing one is fine; the next one comes 3 seconds later.
- **Redis only for fast, temporary data.** The newest position of a rider is in Redis. Only one sample every few seconds goes to PostgreSQL.
- **WebSockets with one-time tickets.** A page first asks for a ticket over normal HTTP, then opens the WebSocket with it. A login token never appears in a URL.

## What happens when something breaks

| What breaks | What the user sees |
|---|---|
| One Kafka broker | Nothing. Each topic has 3 copies, and writes need 2 of them. |
| All of Kafka | Orders still work. Events wait in the outbox. GPS is refused for a moment, and the map says the position is old. |
| A consumer process | Its events wait in Kafka. When it comes back, it continues where it stopped. |
| A bad event | It is retried twice, then parked in a dead-letter topic. An admin can replay it later. |
| Redis | Live pages cannot connect, and the app says so. Positions come from the last sample in PostgreSQL. |
| A rider does not answer | The offer expires, and the next rider is asked. |

## Limits

- It runs on one machine. The whole stack needs about 4 GB of memory: three Kafka brokers, and the road network loaded in two processes.
- It is not deployed online. Free hosting with that much memory was not available without a credit card, so the project runs locally. Screenshots are in the README.
- Drive times use typical road speeds, not live traffic.
- One city only. Places outside the service area are refused.
