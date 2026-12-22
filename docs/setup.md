# Run TrackPulse on your computer

This guide is for Windows, because that is where I built it. On Linux or macOS the steps are the same; only the paths and the Kafka scripts (`bin/` instead of `bin\windows\`) differ.

TrackPulse is not one program but about ten that run together. That sounds like a lot, but each one is a single command.

## What you need

| Program | Version I used | Notes |
|---|---|---|
| Python | 3.13 | |
| Node.js | 22.12 or newer | |
| PostgreSQL | 18 | |
| Redis | 8 | On Windows I used [Memurai](https://www.memurai.com/), which speaks the Redis protocol |
| Java | 21 | Kafka runs on Java |
| Apache Kafka | 4.3 | KRaft mode, no ZooKeeper |

You also need about 4 GB of free memory when everything runs.

## 1. Database

Open `psql` as the `postgres` user and create a user and a database:

```sql
CREATE ROLE trackpulse_app LOGIN PASSWORD 'choose-a-password' CREATEDB;
CREATE DATABASE trackpulse_db OWNER trackpulse_app;
```

`CREATEDB` is only there so that `manage.py test` can create its own test database.

## 2. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Now open `.env` and fill it in. The most important values:

| Variable | What to put in |
|---|---|
| `DJANGO_SECRET_KEY` | A long random string |
| `DJANGO_DEBUG` | `True` on your computer |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | The database from step 1 |
| `TRACKPULSE_JWT_SIGNING_KEY` | Another random string, at least 32 characters |
| `TRACKPULSE_POD_SECRET` | Another random string, at least 32 characters (for the handover codes) |
| `TRACKPULSE_ENABLE_DISPATCH_OFFERS` | `True`, so riders get offers |
| `TRACKPULSE_SERVICE_AREA` | A place OpenStreetMap knows, for example `Gujranwala, Punjab, Pakistan` |
| `KAFKA_BOOTSTRAP_SERVERS` | `127.0.0.1:39092,127.0.0.1:49092,127.0.0.1:59092` |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` |

All other values have sensible defaults. The comments in `.env.example` explain each one.

A quick way to make a random string:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Then create the tables, an admin account, and the road network of the city:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py prepare_road_graph
```

`prepare_road_graph` downloads the streets of the service area from OpenStreetMap once and saves them in `backend/.data/`. It takes a minute or two.

## 3. Kafka with three brokers

I run three Kafka nodes on one computer. Each node is a broker and a controller at the same time (KRaft mode). They only differ in their ID, their ports and their data folder.

Make a folder, for example `C:\trackpulse-kafka`, with a `config` folder in it. This is `config\broker-1.properties`:

```properties
process.roles=broker,controller
node.id=1
controller.quorum.voters=1@127.0.0.1:39093,2@127.0.0.1:49093,3@127.0.0.1:59093
controller.listener.names=CONTROLLER
listeners=PLAINTEXT://127.0.0.1:39092,CONTROLLER://127.0.0.1:39093
advertised.listeners=PLAINTEXT://127.0.0.1:39092
log.dirs=C:/trackpulse-kafka/data/node-1

auto.create.topics.enable=false
default.replication.factor=3
min.insync.replicas=2
offsets.topic.num.partitions=3

# Windows only: Kafka cannot delete or rename files that Windows keeps open.
# Without these lines a deleted topic or an old log segment crashes the brokers.
log.retention.ms=-1
log.cleaner.enable=false
metadata.max.retention.ms=-1
metadata.max.retention.bytes=-1
log.index.size.max.bytes=1048576
```

`broker-2.properties` and `broker-3.properties` are the same, with these changes:

| File | `node.id` | Broker port | Controller port | `log.dirs` |
|---|---|---|---|---|
| broker-1 | 1 | 39092 | 39093 | `.../data/node-1` |
| broker-2 | 2 | 49092 | 49093 | `.../data/node-2` |
| broker-3 | 3 | 59092 | 59093 | `.../data/node-3` |

Format the three data folders once, all with the same cluster ID. Run this in the Kafka folder:

```powershell
$id = .\bin\windows\kafka-storage.bat random-uuid
.\bin\windows\kafka-storage.bat format -t $id -c C:\trackpulse-kafka\config\broker-1.properties
.\bin\windows\kafka-storage.bat format -t $id -c C:\trackpulse-kafka\config\broker-2.properties
.\bin\windows\kafka-storage.bat format -t $id -c C:\trackpulse-kafka\config\broker-3.properties
```

Start each node in its own terminal (node 1 shown; change the number for 2 and 3):

```powershell
$env:KAFKA_HEAP_OPTS = "-Xms64m -Xmx256m"
$env:LOG_DIR = "C:\trackpulse-kafka\logs\node-1"
.\bin\windows\kafka-server-start.bat C:\trackpulse-kafka\config\broker-1.properties
```

Start at least two nodes within a minute. A single node gives up after about 75 seconds, because it cannot find the others.

Create the topics once:

```powershell
$k = "--bootstrap-server", "127.0.0.1:39092"
foreach ($t in "order-events", "dispatch-events", "delivery-events", "location-events") {
    .\bin\windows\kafka-topics.bat @k --create --topic $t --partitions 3 --replication-factor 3
}
foreach ($t in "tracking-dlq", "notifications-dlq", "analytics-dlq") {
    .\bin\windows\kafka-topics.bat @k --create --topic $t --partitions 1 --replication-factor 3
}
```

If the Kafka scripts say "The syntax of the command is incorrect", the folder path is too long for Windows' command line. A short link fixes it: `New-Item -ItemType Junction -Path C:\kafka -Target <your Kafka folder>`, then run everything from `C:\kafka`.

## 4. Start everything

Each line is its own terminal, in the `backend` folder with the virtual environment active. First run this in each terminal, or every worker takes about 450 MB instead of about 100 MB:

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
```

| Terminal | Command | What it does |
|---|---|---|
| 1 | `python manage.py runserver` | The API and the WebSockets |
| 2 | `python manage.py run_outbox_publisher` | Sends saved events to Kafka |
| 3 | `python manage.py run_dispatch_worker` | Finds riders and sends offers |
| 4 | `python manage.py run_offer_expiry_worker` | Closes offers nobody answered |
| 5 | `python manage.py run_event_consumer --group trackpulse-tracking-v1` | Live positions |
| 6 | `python manage.py run_event_consumer --group trackpulse-notifications-v1` | Notifications |
| 7 | `python manage.py run_event_consumer --group trackpulse-analytics-v1` | Daily numbers |

Then the frontend, in one more terminal:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. The API docs are at <http://127.0.0.1:8000/api/docs/>.

## 5. Demo data

An empty system is hard to show. This command creates 19 demo accounts (customers, riders, a dispatcher) and four weeks of past orders, so the dashboards and charts have something to show:

```powershell
python manage.py seed_demo_data --password "choose-a-password"
```

It only runs with `DJANGO_DEBUG=True`, only once per database, never changes existing data, and sends nothing to Kafka. It creates 10 customers, 8 riders and a dispatcher. All demo accounts start with `demo_`, for example `demo_dispatcher@example.com`.

To see a delivery from start to end, open three browser windows with separate profiles (a customer, a rider and the dispatcher):

1. Rider: go online with simulated GPS, and put the vehicle near the city centre.
2. Customer: place an order with a pickup and a drop-off in the city.
3. Rider: accept the offer and drive through the steps.
4. Customer: watch the rider move, then show the handover code.
5. Rider: enter the code. Dispatcher: the numbers and the activity update without a reload.

## 6. Tests

```powershell
cd backend
python manage.py test

cd frontend
npm test
```

The end-to-end tests need the whole system running, and the demo accounts with a password:

```powershell
$env:E2E_PASSWORD = "the password you gave seed_demo_data"
$env:PLAYWRIGHT_CHANNEL = "chrome"
npm run test:e2e
```

They place and cancel real orders, so run them against a development database only.

## Common problems

| Problem | Fix |
|---|---|
| `runserver` says the port is in use | An old server is still running. Find it with `Get-NetTCPConnection -LocalPort 8000` and stop that process. |
| Pages are slow on `localhost` | Use `127.0.0.1`. On Windows `localhost` tries IPv6 first. |
| Redis stopped after some days | Memurai's free developer edition stops after 10 days. Start it again with `Start-Service Memurai` in an administrator terminal. |
| No rider gets an offer | Check `TRACKPULSE_ENABLE_DISPATCH_OFFERS=True`, that the dispatch worker runs, and that the rider is within 10 km of the pickup. |
| An order outside the city is refused | That is on purpose: it is outside `TRACKPULSE_SERVICE_AREA`. |
| A worker uses a lot of memory | Set `OPENBLAS_NUM_THREADS=1` before starting it. |
