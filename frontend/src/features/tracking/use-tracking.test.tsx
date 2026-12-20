import { act, renderHook } from "@testing-library/react";

import type { LiveMessage } from "@/services/live-messages";

import { useTracking } from "./use-tracking";

let receive: (message: LiveMessage) => void;
vi.mock("@/hooks/use-live-channel", () => ({
    useLiveChannel: (path: string | null, onMessage: (message: LiveMessage) => void) => {
        receive = (message) => act(() => onMessage(message));
        return path === null ? "closed" : "live";
    },
}));

const place = (sequence: number, longitude: number) => ({ latitude: 32.17, longitude, sequence, recorded_at: "2026-12-20T10:00:00+00:00" });
const snapshot = (rider_id: number | null, location: (ReturnType<typeof place> & { is_stale: boolean }) | null): LiveMessage => ({
    type: "tracking.snapshot", delivery_id: 7, status: rider_id === null ? "PLACED" : "IN_TRANSIT", rider_id, location,
});
const update = (sequence: number, longitude: number, rider_id = 1): LiveMessage => ({
    type: "location.update", delivery_id: 7, status: "IN_TRANSIT", rider_id, ...place(sequence, longitude),
});

const follow = () => renderHook(() => useTracking(7)).result;

test("only newer positions move the rider", () => {
    const tracking = follow();
    receive(snapshot(1, { ...place(10, 74.19), is_stale: false }));
    receive(update(12, 74.2));
    receive(update(12, 74.3));
    receive(update(11, 74.4));
    receive(snapshot(1, { ...place(10, 74.19), is_stale: false }));
    expect(tracking.current.position?.lng).toBe(74.2);
});

test("a lost signal keeps the last position, marked as old", () => {
    const tracking = follow();
    receive(snapshot(1, { ...place(10, 74.19), is_stale: false }));
    receive(snapshot(1, { ...place(10, 74.19), is_stale: true }));
    expect(tracking.current.position).toMatchObject({ lng: 74.19, outdated: true });
    receive(snapshot(1, null));
    expect(tracking.current.position).toMatchObject({ lng: 74.19, outdated: true });
    receive(update(11, 74.21));
    expect(tracking.current.position).toMatchObject({ lng: 74.21, outdated: false });
});

test("the position of an earlier rider is never shown for the next one", () => {
    const tracking = follow();
    receive(update(50, 74.19));
    receive(snapshot(null, null));
    expect(tracking.current).toMatchObject({ riderId: null, position: null, status: "PLACED" });
    // The clock of the new rider's phone may be behind.
    receive(update(40, 74.25, 2));
    expect(tracking.current).toMatchObject({ riderId: 2, position: { lng: 74.25 } });
});

test("the end of the delivery is the last thing to learn", () => {
    const tracking = follow();
    receive(update(10, 74.19));
    receive({ type: "tracking.ended", delivery_id: 7, status: "DELIVERED" });
    expect(tracking.current.status).toBe("DELIVERED");
});
