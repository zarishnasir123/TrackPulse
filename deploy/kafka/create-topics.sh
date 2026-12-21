#!/usr/bin/env bash
# Creates the topics of TrackPulse on the three local Kafka nodes. Running it again changes
# nothing, also not the settings of a topic that exists already.
set -euo pipefail

KAFKA_HOME="${KAFKA_HOME:-/opt/kafka}"
BOOTSTRAP="${BOOTSTRAP:-127.0.0.1:39092,127.0.0.1:49092,127.0.0.1:59092}"
DAY_MS=86400000

create() {
    local topic=$1 partitions=$2 retention_days=$3
    "$KAFKA_HOME/bin/kafka-topics.sh" --bootstrap-server "$BOOTSTRAP" --create --if-not-exists \
        --topic "$topic" --partitions "$partitions" --replication-factor 3 \
        --config min.insync.replicas=2 --config retention.ms=$((retention_days * DAY_MS))
}

# Business events. A week is enough to let a consumer catch up after an outage.
create order-events 3 7
create dispatch-events 3 7
create delivery-events 3 7
# A reading every few seconds per rider. Redis and PostgreSQL keep what is needed later.
create location-events 3 1
# Messages that a consumer gave up on, kept for a month to look into them.
create notifications-dlq 1 30
create analytics-dlq 1 30
create tracking-dlq 1 30

"$KAFKA_HOME/bin/kafka-topics.sh" --bootstrap-server "$BOOTSTRAP" --describe --exclude-internal
