import { distance } from "@turf/turf";

export interface LngLat {
    lng: number;
    lat: number;
}

/** [longitude, latitude], the order of GeoJSON. */
export type Position = [number, number];

export const toPosition = ({ lng, lat }: LngLat): Position => [lng, lat];

/** The API sends coordinates as text, so that no digit gets lost. */
export const toLngLat = (latitude: string | number, longitude: string | number): LngLat => ({
    lat: Number(latitude), lng: Number(longitude),
});

/** Where an order starts and ends. */
export const stopsOf = (order: Record<"pickup_latitude" | "pickup_longitude" | "dropoff_latitude" | "dropoff_longitude", string>) => ({
    pickup: toLngLat(order.pickup_latitude, order.pickup_longitude),
    dropoff: toLngLat(order.dropoff_latitude, order.dropoff_longitude),
});

export const kilometresBetween = (from: LngLat, to: LngLat) => distance(toPosition(from), toPosition(to));

/** The smallest box around all points, as [[west, south], [east, north]]. */
export function boundsOf(points: LngLat[]): [Position, Position] {
    const lngs = points.map((point) => point.lng);
    const lats = points.map((point) => point.lat);
    return [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]];
}

/** A road route that knows its length, so that a place on it can be named by kilometres. */
export class MeasuredRoute {
    readonly totalKm: number;
    /** Kilometres from the start to every point. */
    private readonly marks: number[] = [0];

    constructor(readonly points: Position[]) {
        for (let index = 1; index < points.length; index += 1) {
            this.marks.push(this.marks[index - 1]! + distance(points[index - 1]!, points[index]!));
        }
        this.totalKm = this.marks.at(-1)!;
    }

    /** The place on the route that is closest to a point, and how far the point is away from it. */
    locate(point: LngLat): { km: number; offKm: number } {
        // Flat geometry is exact enough within a city, and much cheaper than geodesic one.
        const scale = Math.cos((point.lat * Math.PI) / 180);
        let best = { km: 0, offKm: Infinity };
        let shortest = Infinity;
        for (let index = 1; index < this.points.length; index += 1) {
            const [fromLng, fromLat] = this.points[index - 1]!;
            const [toLng, toLat] = this.points[index]!;
            const [dx, dy] = [(toLng - fromLng) * scale, toLat - fromLat];
            const [px, py] = [(point.lng - fromLng) * scale, point.lat - fromLat];
            const length = dx * dx + dy * dy;
            const share = length === 0 ? 0 : Math.min(1, Math.max(0, (px * dx + py * dy) / length));
            const gap = Math.hypot(px - share * dx, py - share * dy);
            if (gap < shortest) {
                shortest = gap;
                const from = this.marks[index - 1]!;
                best = { km: from + share * (this.marks[index]! - from), offKm: gap * 111.195 };
            }
        }
        return best;
    }

    /** The point that lies this many kilometres after the start. */
    at(km: number): LngLat {
        const next = this.marks.findIndex((mark) => mark >= km);
        if (next <= 0) {
            const [lng, lat] = next === 0 ? this.points[0]! : this.points.at(-1)!;
            return { lng, lat };
        }
        const [from, to] = [this.marks[next - 1]!, this.marks[next]!];
        const share = to === from ? 1 : (km - from) / (to - from);
        const [start, end] = [this.points[next - 1]!, this.points[next]!];
        return { lng: start[0] + share * (end[0] - start[0]), lat: start[1] + share * (end[1] - start[1]) };
    }
}
