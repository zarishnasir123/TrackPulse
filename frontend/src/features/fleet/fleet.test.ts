import type { FleetRider, LiveMessage } from "@/services/live-messages";

import { Fleet } from "./fleet";
import { lookOf } from "./looks";

const location = (sequence: number, longitude = 74.19) => ({
    latitude: 32.17, longitude, sequence, recorded_at: "2026-12-20T10:00:00+00:00", is_stale: false,
});
const rider = (id: number, changes: Partial<FleetRider> = {}): FleetRider => ({
    rider_id: id, username: `rider_${id}`, vehicle_type: "CAR", is_online: true, availability_status: "AVAILABLE", delivery_id: null,
    order_id: null, delivery_status: null, location: location(10), ...changes,
});
const snapshot = (...riders: FleetRider[]): LiveMessage => ({ type: "fleet.snapshot", riders });
const update = (id: number, sequence: number, longitude: number, delivery: Partial<Extract<LiveMessage, { type: "location.update" }>> = {}): LiveMessage => ({
    type: "location.update", rider_id: id, delivery_id: null, status: null, ...location(sequence, longitude), ...delivery,
});

function fleetWith(...messages: LiveMessage[]) {
    const fleet = new Fleet();
    messages.forEach((message) => fleet.accept(message));
    vi.advanceTimersByTime(1000);
    return fleet;
}

const places = (fleet: Fleet) => Object.fromEntries(fleet.getList().map((each) => [each.rider_id, each.location?.longitude]));

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

test("an old snapshot never takes back a newer position", () => {
    const fleet = fleetWith(snapshot(rider(1)), update(1, 20, 74.2), snapshot(rider(1, { availability_status: "RESERVED", location: location(15, 74.195) })));
    expect(places(fleet)).toEqual({ 1: 74.2 });
    // Everything else of the snapshot still counts.
    expect(fleet.getList()[0]!.availability_status).toBe("RESERVED");
});

test("repeated and late positions are ignored", () => {
    const fleet = fleetWith(snapshot(rider(1)), update(1, 20, 74.2), update(1, 20, 74.3), update(1, 12, 74.4));
    expect(places(fleet)).toEqual({ 1: 74.2 });
});

test("riders who went offline disappear, and unknown ones wait for a snapshot", () => {
    const fleet = fleetWith(snapshot(rider(1), rider(2)), snapshot(rider(2)), update(3, 5, 74.1));
    expect(Object.keys(places(fleet))).toEqual(["2"]);
});

test("a finished delivery frees the rider before the next snapshot says so", () => {
    const busy = rider(1, { availability_status: "BUSY", delivery_id: 7, order_id: 9, delivery_status: "ARRIVED_AT_DROPOFF" });
    const fleet = fleetWith(snapshot(busy), update(1, 20, 74.2));
    expect(fleet.getList()[0]).toMatchObject({ availability_status: "AVAILABLE", order_id: null, delivery_status: null });
});

test("many positions lead to few changes of the list", () => {
    const fleet = fleetWith(snapshot(rider(1)));
    const changed = vi.fn();
    fleet.subscribeList(changed);
    for (let number = 1; number <= 50; number += 1) {
        fleet.accept(update(1, 100 + number, 74.19 + number / 100_000));
        vi.advanceTimersByTime(20);
    }
    vi.advanceTimersByTime(1000);
    expect(changed.mock.calls.length).toBeLessThanOrEqual(3);
});

test.each([
    [{ delivery_status: "EN_ROUTE_TO_PICKUP", availability_status: "BUSY" }, "PICKING_UP"],
    [{ delivery_status: "IN_TRANSIT", availability_status: "BUSY", is_online: false }, "DELIVERING"],
    [{ delivery_status: "DELIVERY_EXCEPTION", availability_status: "BUSY" }, "PROBLEM"],
    [{ availability_status: "RESERVED" }, "RESERVED"],
    [{ is_online: false }, "OFFLINE"],
] as [Partial<FleetRider>, string][])("%o is shown as %s", (changes, look) => {
    expect(lookOf(rider(1, changes))).toBe(look);
});
