import type { FleetRider } from "@/services/live-messages";
import type { DeliveryStatus } from "@/types/api";

/** What a dispatcher wants to see at a glance. It combines the availability with the current delivery. */
export type Look = "AVAILABLE" | "RESERVED" | "ASSIGNED" | "PICKING_UP" | "DELIVERING" | "RETURNING" | "PROBLEM" | "OFFLINE";
export type MarkerLook = Look | "STALE";

/** The colours carry a white symbol on the map. In lists the name stands next to them. */
export const LOOKS: Record<MarkerLook, { label: string; color: string }> = {
    AVAILABLE: { label: "Available", color: "#12805c" },
    RESERVED: { label: "Reserved", color: "#b7690b" },
    ASSIGNED: { label: "Assigned", color: "#2f62c9" },
    PICKING_UP: { label: "Picking up", color: "#7a4fc0" },
    DELIVERING: { label: "Delivering", color: "#0a7783" },
    RETURNING: { label: "Returning", color: "#8a5a2b" },
    PROBLEM: { label: "Problem", color: "#c22f2a" },
    OFFLINE: { label: "Offline", color: "#5f6c82" },
    STALE: { label: "No GPS signal", color: "#5f6c82" },
};

const BY_DELIVERY: Partial<Record<DeliveryStatus, Look>> = {
    ASSIGNED: "ASSIGNED",
    EN_ROUTE_TO_PICKUP: "PICKING_UP",
    ARRIVED_AT_PICKUP: "PICKING_UP",
    PICKED_UP: "DELIVERING",
    IN_TRANSIT: "DELIVERING",
    ARRIVED_AT_DROPOFF: "DELIVERING",
    DELIVERY_EXCEPTION: "PROBLEM",
    RETURN_REQUIRED: "RETURNING",
    RETURNING: "RETURNING",
};

export function lookOf({ is_online, availability_status, delivery_status }: Pick<FleetRider, "is_online" | "availability_status" | "delivery_status">): Look {
    const working = delivery_status && BY_DELIVERY[delivery_status];
    if (working) {
        return working;
    }
    if (!is_online) {
        return "OFFLINE";
    }
    return availability_status === "BUSY" ? "ASSIGNED" : availability_status;
}
