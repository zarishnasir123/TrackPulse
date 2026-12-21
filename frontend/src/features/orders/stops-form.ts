import { z } from "zod";

import { kilometresBetween } from "@/features/map/geometry";
import type { StopKind } from "@/features/map/stops";
import type { NewOrder } from "@/types/api";

const SHORTEST_WAY_KM = 0.02;

const stop = (name: string) => z.object({
    address: z.string().trim().max(255, "Use at most 255 characters."),
    point: z.object({ lng: z.number().min(-180).max(180), lat: z.number().min(-90).max(90) }).nullable(),
    /** Radius in metres, as long as the pin is exactly where the device was found. */
    accuracy: z.number().nullable(),
    /** The customer has checked the pin and the address. Only then may an order use them. */
    confirmed: z.boolean(),
}).superRefine(({ address, point, confirmed }, context) => {
    const message = !point ? `Choose the ${name} first.`
        : !address ? `Describe the ${name}, so that the rider finds it.`
            : !confirmed ? `Check the ${name} and confirm it.` : null;
    if (message) {
        context.addIssue({ code: "custom", path: ["address"], message });
    }
});

export const orderSchema = z.object({
    pickup: stop("pickup"),
    dropoff: stop("drop-off"),
    description: z.string().trim().max(2000),
    delivery_instructions: z.string().trim().max(2000),
}).refine(({ pickup, dropoff }) => !pickup.point || !dropoff.point || kilometresBetween(pickup.point, dropoff.point) > SHORTEST_WAY_KM, {
    path: ["dropoff", "address"], message: "Pickup and drop-off are the same place.",
});

export type OrderFields = z.infer<typeof orderSchema>;
export type StopFields = OrderFields[StopKind];

export const EMPTY_STOP: StopFields = { address: "", point: null, accuracy: null, confirmed: false };

/** Where the server's answer belongs in this form. */
export const FIELD_OF: Record<string, "pickup.address" | "dropoff.address" | "description" | "delivery_instructions"> = {
    pickup_address: "pickup.address", pickup_latitude: "pickup.address", pickup_longitude: "pickup.address",
    dropoff_address: "dropoff.address", dropoff_latitude: "dropoff.address", dropoff_longitude: "dropoff.address",
    description: "description", delivery_instructions: "delivery_instructions",
};

export function toNewOrder({ pickup, dropoff, description, delivery_instructions }: OrderFields): NewOrder {
    return {
        pickup_address: pickup.address,
        pickup_latitude: pickup.point!.lat.toFixed(6),
        pickup_longitude: pickup.point!.lng.toFixed(6),
        dropoff_address: dropoff.address,
        dropoff_latitude: dropoff.point!.lat.toFixed(6),
        dropoff_longitude: dropoff.point!.lng.toFixed(6),
        description,
        delivery_instructions,
    };
}
