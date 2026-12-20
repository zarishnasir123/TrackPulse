import { z } from "zod";

const deliveryStatus = z.enum([
    "PLACED", "ASSIGNED", "EN_ROUTE_TO_PICKUP", "ARRIVED_AT_PICKUP", "PICKED_UP", "IN_TRANSIT", "ARRIVED_AT_DROPOFF",
    "DELIVERED", "CANCELLED", "DELIVERY_EXCEPTION", "RETURN_REQUIRED", "RETURNING", "RETURNED",
]);

const position = {
    latitude: z.number(),
    longitude: z.number(),
    /** Only grows for a rider. A position with a smaller number is older than the one on the screen. */
    sequence: z.number(),
    recorded_at: z.string(),
};
const location = z.object({ ...position, is_stale: z.boolean() });

const fleetRider = z.object({
    rider_id: z.number(),
    username: z.string(),
    vehicle_type: z.enum(["BICYCLE", "MOTORCYCLE", "CAR", ""]),
    is_online: z.boolean(),
    availability_status: z.enum(["AVAILABLE", "RESERVED", "BUSY"]),
    delivery_id: z.number().nullable(),
    order_id: z.number().nullable(),
    delivery_status: deliveryStatus.nullable(),
    location: location.nullable(),
});

const notification = z.object({
    id: z.number(),
    event_id: z.string(),
    event_type: z.string(),
    category: z.enum(["order", "assignment", "dispatch", "delivery"]),
    title: z.string(),
    message: z.string(),
    order_id: z.number(),
    delivery_id: z.number(),
    occurred_at: z.string(),
    read_at: z.string().nullable(),
});

const liveMessage = z.discriminatedUnion("type", [
    z.object({
        type: z.literal("tracking.snapshot"), delivery_id: z.number(), status: deliveryStatus,
        rider_id: z.number().nullable(), location: location.nullable(),
    }),
    z.object({ type: z.literal("tracking.ended"), delivery_id: z.number(), status: deliveryStatus }),
    z.object({
        type: z.literal("location.update"), delivery_id: z.number().nullable(), status: deliveryStatus.nullable(),
        rider_id: z.number(), ...position,
    }),
    z.object({ type: z.literal("fleet.snapshot"), riders: z.array(fleetRider) }),
    z.object({ type: z.literal("updates.snapshot"), unread_count: z.number() }),
    z.object({ type: z.literal("notification.created"), notification }),
    z.object({
        type: z.literal("operations.changed"), topic: z.enum(["analytics", "delivery", "dispatch"]),
        order_id: z.number().nullable(),
    }),
]);

export type LiveMessage = z.infer<typeof liveMessage>;
export type FleetRider = z.infer<typeof fleetRider>;

/** Return the message, or null if it is not one this version of the app understands. */
export function parseLiveMessage(text: string): LiveMessage | null {
    try {
        return liveMessage.safeParse(JSON.parse(text)).data ?? null;
    } catch {
        return null;
    }
}
