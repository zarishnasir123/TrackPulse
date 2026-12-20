import { type Frame, Glide } from "@/features/map/glide";
import type { FleetRider, LiveMessage } from "@/services/live-messages";

export interface TrackedRider extends FleetRider {
    /** When the newest position reached this browser. */
    receivedAt: number;
}

interface Entry {
    rider: TrackedRider;
    glide: Glide;
    frame: Frame | null;
}

/** Positions of many riders arrive all the time. The lists do not have to follow every single one. */
const LIST_REFRESH_MS = 500;

/**
 * All riders of the live fleet channel, outside of React.
 *
 * The map reads every frame from here. React components only get a new list twice a second.
 */
export class Fleet {
    private readonly entries = new Map<number, Entry>();
    private readonly frameListeners = new Set<() => void>();
    private readonly listListeners = new Set<() => void>();
    private list: TrackedRider[] = [];
    private timer: ReturnType<typeof setTimeout> | undefined;

    accept(message: LiveMessage) {
        if (message.type === "fleet.snapshot") {
            const present = new Set(message.riders.map((rider) => rider.rider_id));
            for (const [id, { glide }] of this.entries) {
                if (!present.has(id)) {
                    glide.stop();
                    this.entries.delete(id);
                }
            }
            message.riders.forEach((rider) => this.update(rider));
        } else if (message.type === "location.update") {
            const known = this.entries.get(message.rider_id)?.rider;
            // An unknown rider has just come online. The next snapshot tells who they are.
            if (known) {
                const { latitude, longitude, sequence, recorded_at, delivery_id, status } = message;
                const finished = delivery_id === null && known.delivery_id !== null;
                this.update({
                    ...known,
                    delivery_id,
                    order_id: delivery_id === known.delivery_id ? known.order_id : null,
                    delivery_status: status,
                    availability_status: finished ? "AVAILABLE" : known.availability_status,
                    location: { latitude, longitude, sequence, recorded_at, is_stale: false },
                });
            }
        } else {
            return;
        }
        this.notifyFrames();
        this.timer ??= setTimeout(() => {
            this.timer = undefined;
            this.publish();
        }, this.list.length === 0 ? 0 : LIST_REFRESH_MS);
    }

    private update(rider: FleetRider) {
        const entry = this.entries.get(rider.rider_id);
        const known = entry?.rider.location;
        const { location } = rider;
        // A snapshot may have been read before the last position arrived. The newer one wins.
        const isNew = location !== null && (!known || location.sequence > known.sequence);
        if (!entry) {
            const glide = new Glide();
            const created: Entry = { rider: { ...rider, receivedAt: Date.now() }, glide, frame: null };
            glide.subscribe((frame) => {
                created.frame = frame;
                this.notifyFrames();
            });
            this.entries.set(rider.rider_id, created);
            if (location) {
                glide.moveTo({ lng: location.longitude, lat: location.latitude });
            }
            return;
        }
        entry.rider = {
            ...rider,
            // The same position again can still bring the news that it has become old.
            location: isNew || !known ? location : { ...known, is_stale: location?.sequence === known.sequence ? location.is_stale : known.is_stale },
            receivedAt: isNew ? Date.now() : entry.rider.receivedAt,
        };
        if (isNew) {
            entry.glide.moveTo({ lng: location.longitude, lat: location.latitude });
        }
    }

    private notifyFrames() {
        this.frameListeners.forEach((listener) => listener());
    }

    private publish() {
        this.list = [...this.entries.values()].map((entry) => entry.rider);
        this.listListeners.forEach((listener) => listener());
    }

    /** Where everybody is right now, in the middle of their movement. */
    frames() {
        return [...this.entries.values()].flatMap(({ rider, frame }) => (frame ? [{ rider, frame }] : []));
    }

    glideOf(riderId: number) {
        return this.entries.get(riderId)?.glide ?? null;
    }

    readonly getList = () => this.list;

    readonly subscribeList = (listener: () => void) => {
        this.listListeners.add(listener);
        return () => {
            this.listListeners.delete(listener);
        };
    };

    subscribeFrames(listener: () => void) {
        this.frameListeners.add(listener);
        return () => {
            this.frameListeners.delete(listener);
        };
    }

    stop() {
        clearTimeout(this.timer);
        this.timer = undefined;
        this.entries.forEach(({ glide }) => glide.stop());
    }
}
