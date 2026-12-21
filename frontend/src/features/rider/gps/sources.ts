import type { LngLat, MeasuredRoute } from "@/features/map/geometry";

export interface Fix extends LngLat {
    /** Radius in metres that the phone is sure about. */
    accuracy: number;
    /** When it was measured, by this device's clock. */
    at: number;
}

export interface GpsDevice {
    /** The position right now, or an error that says why there is none. */
    read(): Promise<Fix>;
    stop(): void;
}

export class GpsProblem extends Error {
    constructor(message: string, readonly denied = false) {
        super(message);
    }
}

const FRESH_MS = 2500;

function explain(error: GeolocationPositionError) {
    if (error.code === error.PERMISSION_DENIED) {
        return new GpsProblem("This page may not use your location. Allow it in the browser's settings for this page.", true);
    }
    return new GpsProblem(error.code === error.TIMEOUT
        ? "There is no GPS signal yet. Go outside or near a window."
        : "This device can't find its position right now.");
}

const toFix = ({ coords, timestamp }: GeolocationPosition): Fix => ({
    lng: coords.longitude, lat: coords.latitude, accuracy: Math.max(1, coords.accuracy), at: timestamp,
});

/**
 * The real position of the phone.
 *
 * A browser reports a watched position only when it changes. So while the rider drives, the watch
 * delivers, and while they stand still, the phone has to be asked where it is.
 */
export class PhoneGps implements GpsDevice {
    private latest: Fix | null = null;
    private watch: number | null = null;
    private stopped = false;

    constructor() {
        if (!("geolocation" in navigator)) {
            throw new GpsProblem("This browser has no access to GPS.");
        }
    }

    read(): Promise<Fix> {
        if (this.latest && Date.now() - this.latest.at < FRESH_MS) {
            return Promise.resolve(this.latest);
        }
        // With a running watch the browser would wait for the next change here too.
        this.unwatch();
        const askedAt = Date.now();
        return new Promise((resolve, reject) => {
            navigator.geolocation.getCurrentPosition(
                (position) => {
                    const fix = toFix(position);
                    // It is the answer to "where are you now", even if the last movement is longer ago.
                    this.latest = { ...fix, at: Math.max(fix.at, askedAt) };
                    this.listen();
                    resolve(this.latest);
                },
                (error) => reject(explain(error)),
                { enableHighAccuracy: true, maximumAge: 0, timeout: 12_000 },
            );
        });
    }

    stop() {
        this.stopped = true;
        this.unwatch();
    }

    private listen() {
        if (!this.stopped) {
            this.watch = navigator.geolocation.watchPosition(
                (position) => {
                    this.latest = toFix(position);
                },
                // The next read() asks again and then says what is wrong.
                () => {},
                { enableHighAccuracy: true, maximumAge: 0 },
            );
        }
    }

    private unwatch() {
        if (this.watch !== null) {
            navigator.geolocation.clearWatch(this.watch);
            this.watch = null;
        }
    }
}

/** After a pause of the whole computer the vehicle continues. It does not jump ahead. */
const LONGEST_STEP_MS = 10_000;

/** A vehicle that exists only in this page. It drives along a real road route at a constant speed. */
export class SimulatedGps implements GpsDevice {
    paused = false;
    private route: MeasuredRoute | null = null;
    private km = 0;
    private movedAt = Date.now();

    constructor(private place: LngLat, public speedKmh: number) {}

    get position() {
        return this.place;
    }

    get remainingKm() {
        return this.route ? this.route.totalKm - this.km : null;
    }

    drive(route: MeasuredRoute) {
        this.move();
        this.route = route;
        this.km = 0;
    }

    park() {
        this.move();
        this.route = null;
    }

    /** Somewhere else at once, for a demo. It stands there until it gets a way to drive. */
    placeAt(point: LngLat) {
        this.route = null;
        this.km = 0;
        this.place = { lng: point.lng, lat: point.lat };
        this.movedAt = Date.now();
    }

    read(): Promise<Fix> {
        this.move();
        return Promise.resolve({ ...this.place, accuracy: 5, at: Date.now() });
    }

    stop() {
        this.route = null;
    }

    private move() {
        const now = Date.now();
        const elapsed = Math.min(LONGEST_STEP_MS, now - this.movedAt);
        this.movedAt = now;
        if (this.route && !this.paused) {
            this.km = Math.min(this.route.totalKm, this.km + (this.speedKmh * elapsed) / 3_600_000);
            this.place = this.route.at(this.km);
        }
    }
}
