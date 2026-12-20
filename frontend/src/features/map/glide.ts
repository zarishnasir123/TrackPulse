import { bearing } from "@turf/turf";

import { kilometresBetween, type LngLat, toPosition } from "./geometry";

export interface Frame extends LngLat {
    /** Degrees clockwise from north, or null as long as the rider has not moved. */
    heading: number | null;
}

const LONGEST_GLIDE_MS = 5000;
const SHORTEST_GLIDE_MS = 300;
/** After a longer silence or a bigger jump nobody knows the way in between, so nothing is animated. */
const LONGEST_GAP_MS = 15_000;
const LONGEST_JUMP_KM = 0.5;
/** GPS of a standing phone wanders around a little. That is no direction. */
const SHORTEST_MOVE_KM = 0.003;

const shortestTurn = (from: number, to: number) => ((to - from + 540) % 360) - 180;

/**
 * Moves a marker smoothly between real positions.
 *
 * It only ever shows places between the last two reported ones. It never guesses where the rider
 * may be next, so without new positions the marker stands still.
 */
export class Glide {
    private shown: Frame | null = null;
    private from: Frame | null = null;
    private target: Frame | null = null;
    private startedAt = 0;
    private duration = 0;
    private arrivedAt = 0;
    private timer = 0;
    private readonly listeners = new Set<(frame: Frame) => void>();

    constructor(private readonly still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches) {}

    /** Get every frame, starting with the current one. Return a function that ends it. */
    subscribe(listener: (frame: Frame) => void) {
        this.listeners.add(listener);
        if (this.shown) {
            listener(this.shown);
        }
        return () => {
            this.listeners.delete(listener);
        };
    }

    /** A new position has arrived. Return how long the marker will take to get there. */
    moveTo(point: LngLat): number {
        const now = performance.now();
        const gap = now - this.arrivedAt;
        this.arrivedAt = now;
        const previous = this.target;
        const moved = previous ? kilometresBetween(previous, point) : 0;
        const heading = previous && moved > SHORTEST_MOVE_KM
            ? (bearing(toPosition(previous), toPosition(point)) + 360) % 360
            : (previous?.heading ?? null);
        this.target = { lng: point.lng, lat: point.lat, heading };

        if (!this.shown || gap > LONGEST_GAP_MS || kilometresBetween(this.shown, point) > LONGEST_JUMP_KM || this.still()) {
            this.stop();
            this.show(this.target);
            return 0;
        }
        this.from = this.shown;
        this.startedAt = now;
        // As long as the time between two positions, so that the marker arrives when the next one does.
        this.duration = Math.min(LONGEST_GLIDE_MS, Math.max(SHORTEST_GLIDE_MS, gap));
        if (!this.timer) {
            this.timer = requestAnimationFrame(this.step);
        }
        return this.duration;
    }

    stop() {
        cancelAnimationFrame(this.timer);
        this.timer = 0;
    }

    /** Forget everything, because the next position belongs to another rider. */
    reset() {
        this.stop();
        this.shown = null;
        this.from = null;
        this.target = null;
    }

    private readonly step = (now: number) => {
        const { from, target } = this;
        if (!from || !target) {
            return;
        }
        const share = Math.min(1, Math.max(0, (now - this.startedAt) / this.duration));
        // Turn in the first part of the way. A vehicle does not drive sideways.
        const turned = Math.min(1, share * 4);
        this.show({
            lng: from.lng + share * (target.lng - from.lng),
            lat: from.lat + share * (target.lat - from.lat),
            heading: from.heading === null || target.heading === null
                ? target.heading
                : (from.heading + turned * shortestTurn(from.heading, target.heading) + 360) % 360,
        });
        this.timer = share < 1 ? requestAnimationFrame(this.step) : 0;
    };

    private show(frame: Frame) {
        this.shown = frame;
        this.listeners.forEach((listener) => listener(frame));
    }
}
