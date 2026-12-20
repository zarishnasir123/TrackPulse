import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";

import { queryClient } from "@/app/query-client";
import type { LiveMessage } from "@/services/live-messages";
import type { DeliveryStatus, Order } from "@/types/api";

import { useLiveOrder } from "./use-live-order";

let channel: string | null;
let receive: (message: LiveMessage) => void;
vi.mock("@/hooks/use-live-channel", () => ({
    useLiveChannel: (path: string | null, onMessage: (message: LiveMessage) => void) => {
        channel = path;
        receive = (message) => act(() => onMessage(message));
        return path === null ? "closed" : "live";
    },
}));

const order = (status: DeliveryStatus) => ({
    id: 9, pickup_latitude: "32.170000", pickup_longitude: "74.190000", dropoff_latitude: "32.180000", dropoff_longitude: "74.200000",
    delivery: { id: 7, status, assigned_rider_id: null },
}) as Order;
const snapshot = (status: DeliveryStatus): LiveMessage => ({ type: "tracking.snapshot", delivery_id: 7, status, rider_id: null, location: null });

function follow(status: DeliveryStatus) {
    return renderHook(({ current }) => useLiveOrder(order(current)), {
        initialProps: { current: status },
        wrapper: ({ children }: PropsWithChildren) => <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>,
    });
}

test("the live channel is ahead of the order while the delivery is running", () => {
    const { result } = follow("PICKED_UP");
    receive(snapshot("IN_TRANSIT"));
    expect(result.current).toMatchObject({ status: "IN_TRANSIT", over: false });
});

test("after the end the customer does not see the rider any more", () => {
    const { result } = follow("ARRIVED_AT_DROPOFF");
    receive({
        type: "location.update", delivery_id: 7, status: "ARRIVED_AT_DROPOFF", rider_id: 3, latitude: 32.18, longitude: 74.2, sequence: 5,
        recorded_at: "2026-12-20T10:00:00+00:00",
    });
    expect(result.current.position).toMatchObject({ lng: 74.2 });
    receive({ type: "tracking.ended", delivery_id: 7, status: "DELIVERED" });
    expect(result.current).toMatchObject({ status: "DELIVERED", over: true, position: null });
});

test("a cancelled order is over, even if the channel never said so", () => {
    const { result, rerender } = follow("PLACED");
    receive(snapshot("PLACED"));
    rerender({ current: "CANCELLED" });
    expect(result.current).toMatchObject({ status: "CANCELLED", over: true });
    expect(channel).toBeNull();
});
