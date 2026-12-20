import {
    Ban,
    CircleAlert,
    CircleCheckBig,
    ClipboardCheck,
    Clock3,
    Home,
    type LucideIcon,
    MapPinCheck,
    Navigation,
    PackageCheck,
    PackageOpen,
    RotateCcw,
    Search,
    Truck,
    UserRoundCheck,
    UserRoundSearch,
} from "lucide-react";

import type { AttemptOutcome, Availability, DeliveryStatus, ExceptionReason, JobStatus, OfferStatus, VehicleType } from "@/types/api";

export type Tone = "neutral" | "info" | "primary" | "warning" | "success" | "danger";

interface StatusInfo {
    label: string;
    tone: Tone;
    icon: LucideIcon;
    /** What it means for the customer, in one sentence. */
    detail: string;
    /** The name of the step once it is over, if it differs. */
    past?: string;
}

/** Every state of the backend's delivery state machine (backend/orders/lifecycle.py), and no other. */
export const DELIVERY_STATUS: Record<DeliveryStatus, StatusInfo> = {
    PLACED: {
        label: "Searching for a rider", tone: "info", icon: UserRoundSearch,
        detail: "The order is placed. The nearest free rider is being asked.", past: "Order placed",
    },
    ASSIGNED: { label: "Rider assigned", tone: "primary", icon: UserRoundCheck, detail: "A rider has accepted the delivery." },
    EN_ROUTE_TO_PICKUP: {
        label: "Heading to pickup", tone: "primary", icon: Navigation, detail: "The rider is on the way to the pickup.",
    },
    ARRIVED_AT_PICKUP: { label: "At pickup", tone: "primary", icon: MapPinCheck, detail: "The rider has arrived at the pickup." },
    PICKED_UP: { label: "Picked up", tone: "primary", icon: PackageOpen, detail: "The parcel is with the rider." },
    IN_TRANSIT: { label: "In transit", tone: "primary", icon: Truck, detail: "The parcel is on its way to the destination." },
    ARRIVED_AT_DROPOFF: {
        label: "At destination", tone: "warning", icon: Home,
        detail: "The rider has arrived. Share the handover code to receive the parcel.",
    },
    DELIVERED: { label: "Delivered", tone: "success", icon: CircleCheckBig, detail: "The parcel was handed over." },
    CANCELLED: { label: "Cancelled", tone: "neutral", icon: Ban, detail: "The order was cancelled." },
    DELIVERY_EXCEPTION: {
        label: "Problem reported", tone: "danger", icon: CircleAlert,
        detail: "The rider reported a problem. A dispatcher is looking into it.",
    },
    RETURN_REQUIRED: { label: "Return required", tone: "warning", icon: RotateCcw, detail: "The parcel goes back to the pickup." },
    RETURNING: {
        label: "Returning", tone: "warning", icon: RotateCcw, detail: "The rider is bringing the parcel back to the pickup.",
    },
    RETURNED: { label: "Returned", tone: "neutral", icon: PackageCheck, detail: "The parcel is back at the pickup." },
};

/** The way of a delivery without problems. */
export const MAIN_STEPS: DeliveryStatus[] = [
    "PLACED", "ASSIGNED", "EN_ROUTE_TO_PICKUP", "ARRIVED_AT_PICKUP", "PICKED_UP", "IN_TRANSIT", "ARRIVED_AT_DROPOFF", "DELIVERED",
];
export const FINISHED_STATUSES: ReadonlySet<DeliveryStatus> = new Set(["DELIVERED", "CANCELLED", "RETURNED"]);
export const DELIVERY_STATUSES = Object.keys(DELIVERY_STATUS) as DeliveryStatus[];

const TO_PICKUP: ReadonlySet<DeliveryStatus> = new Set([
    "ASSIGNED", "EN_ROUTE_TO_PICKUP", "ARRIVED_AT_PICKUP", "RETURN_REQUIRED", "RETURNING",
]);
const TO_DROPOFF: ReadonlySet<DeliveryStatus> = new Set(["PICKED_UP", "IN_TRANSIT", "ARRIVED_AT_DROPOFF"]);

/** Where the rider has to go next, or null if the delivery does not need them to go anywhere. */
export function nextStop(status: DeliveryStatus): "pickup" | "dropoff" | null {
    return TO_PICKUP.has(status) ? "pickup" : TO_DROPOFF.has(status) ? "dropoff" : null;
}

/** How much of the way is done, for progress bars. Null when a delivery left the normal way. */
export function progressOf(status: DeliveryStatus) {
    const step = MAIN_STEPS.indexOf(status);
    return step === -1 ? null : step / (MAIN_STEPS.length - 1);
}

export const JOB_STATUS: Record<JobStatus, { label: string; tone: Tone; icon: LucideIcon; detail: string }> = {
    PENDING: { label: "Pending", tone: "neutral", icon: Clock3, detail: "Waits for a dispatch worker." },
    SEARCHING: { label: "Searching", tone: "info", icon: Search, detail: "A worker is looking for the nearest rider." },
    CANDIDATE_READY: { label: "Candidate ready", tone: "info", icon: UserRoundSearch, detail: "A rider was found but not asked yet." },
    WAITING_FOR_RESPONSE: {
        label: "Waiting for rider", tone: "primary", icon: ClipboardCheck, detail: "A rider has the offer and is reserved.",
    },
    RETRY_SCHEDULED: { label: "Retry scheduled", tone: "warning", icon: RotateCcw, detail: "Nobody was found. The next search is planned." },
    ASSIGNED: { label: "Assigned", tone: "success", icon: CircleCheckBig, detail: "A rider has accepted." },
    ESCALATED: { label: "Escalated", tone: "danger", icon: CircleAlert, detail: "The search ran out of time. A dispatcher has to act." },
    CANCELLED: { label: "Cancelled", tone: "neutral", icon: Ban, detail: "The order was cancelled before a rider accepted." },
};
export const JOB_STATUSES = Object.keys(JOB_STATUS) as JobStatus[];

export const OFFER_STATUS: Record<OfferStatus, { label: string; tone: Tone }> = {
    PENDING: { label: "Waiting for answer", tone: "info" },
    ACCEPTED: { label: "Accepted", tone: "success" },
    REJECTED: { label: "Rejected", tone: "danger" },
    EXPIRED: { label: "Expired", tone: "warning" },
    CANCELLED: { label: "Withdrawn", tone: "neutral" },
};

export const ATTEMPT_OUTCOME: Record<AttemptOutcome, { label: string; tone: Tone }> = {
    RUNNING: { label: "Running", tone: "info" },
    CANDIDATE_READY: { label: "Rider found", tone: "success" },
    NO_CANDIDATES: { label: "No rider found", tone: "warning" },
    ROUTING_UNAVAILABLE: { label: "Routing unavailable", tone: "danger" },
    OUTSIDE_SERVICE_AREA: { label: "Outside service area", tone: "danger" },
    LEASE_EXPIRED: { label: "Worker lost its lease", tone: "warning" },
    DEADLINE_REACHED: { label: "Deadline reached", tone: "danger" },
    CANCELLED: { label: "Cancelled", tone: "neutral" },
    ERROR: { label: "Unexpected error", tone: "danger" },
};

/** The codes that backend/dispatch/engine.py stores, in words. */
export const FAILURE_REASONS: Record<string, string> = {
    no_routable_candidates: "No free rider with a current position was in range.",
    pickup_outside_service_area: "The pickup is outside the service area.",
    road_graph_unavailable: "The road network could not be loaded.",
    dispatch_search_failed: "The search failed unexpectedly.",
    dispatch_deadline_reached: "The time for the search was over.",
};

export const AVAILABILITY: Record<Availability | "OFFLINE", { label: string; tone: Tone }> = {
    AVAILABLE: { label: "Available", tone: "success" },
    RESERVED: { label: "Reserved", tone: "warning" },
    BUSY: { label: "Busy", tone: "primary" },
    OFFLINE: { label: "Offline", tone: "neutral" },
};

export const EXCEPTION_REASONS: Record<ExceptionReason, string> = {
    RIDER_BREAKDOWN: "Breakdown or accident",
    PICKUP_UNAVAILABLE: "Nobody at the pickup",
    CUSTOMER_UNAVAILABLE: "Nobody at the destination",
    UNSAFE_LOCATION: "The place is not safe",
    DAMAGED_PARCEL: "The parcel is damaged",
    OTHER: "Something else",
};

export const VEHICLE_LABELS: Record<VehicleType, string> = {
    BICYCLE: "Bicycle", MOTORCYCLE: "Motorcycle", CAR: "Car", "": "No vehicle set",
};
