/** The contracts of the Django API, as documented in backend/core/openapi.json. */

export type Role = "CUSTOMER" | "RIDER" | "DISPATCHER" | "ADMIN";

export type DeliveryStatus =
    | "PLACED"
    | "ASSIGNED"
    | "EN_ROUTE_TO_PICKUP"
    | "ARRIVED_AT_PICKUP"
    | "PICKED_UP"
    | "IN_TRANSIT"
    | "ARRIVED_AT_DROPOFF"
    | "DELIVERED"
    | "CANCELLED"
    | "DELIVERY_EXCEPTION"
    | "RETURN_REQUIRED"
    | "RETURNING"
    | "RETURNED";

export type Availability = "AVAILABLE" | "RESERVED" | "BUSY";
/** Empty until the rider has chosen one. */
export type VehicleType = "BICYCLE" | "MOTORCYCLE" | "CAR" | "";

export interface User {
    id: number;
    username: string;
    email: string;
    role: Role;
}

export interface AuthSession {
    id: string;
    device: string;
    created_at: string;
    last_refreshed_at: string | null;
    expires_at: string;
    is_current: boolean;
}

export interface Page<T> {
    count: number;
    page: number;
    page_size: number;
    results: T[];
}

export interface RiderSummary {
    id: number;
    name: string;
    vehicle_type: VehicleType;
}

export interface StatusChange {
    previous_status: DeliveryStatus | null;
    new_status: DeliveryStatus;
    actor_id: number | null;
    created_at: string;
}

export interface Delivery {
    id: number;
    status: DeliveryStatus;
    created_at: string;
    assigned_rider_id: number | null;
    assigned_rider: RiderSummary | null;
    assigned_at: string | null;
    picked_up_at: string | null;
    delivered_at: string | null;
    cancelled_at: string | null;
    returned_at: string | null;
    can_cancel: boolean;
    /** Only on a single order, not in lists. */
    status_history?: StatusChange[];
}

export interface Order {
    id: number;
    customer_id: number;
    customer_name: string;
    pickup_address: string;
    pickup_latitude: string;
    pickup_longitude: string;
    dropoff_address: string;
    dropoff_latitude: string;
    dropoff_longitude: string;
    description: string;
    delivery_instructions: string;
    created_at: string;
    updated_at: string;
    delivery: Delivery;
}

export interface NewOrder {
    pickup_address: string;
    pickup_latitude: string;
    pickup_longitude: string;
    dropoff_address: string;
    dropoff_latitude: string;
    dropoff_longitude: string;
    description: string;
    delivery_instructions: string;
}

export interface OrderSummary {
    total: number;
    active: number;
    finished: number;
    by_status: Record<DeliveryStatus, number>;
}

export interface HandoverCode {
    id: string;
    otp: string;
    expires_at: string;
}

export interface LocationSample {
    latitude: string;
    longitude: string;
    recorded_at: string;
    received_at: string | null;
    accuracy_meters: number | null;
}

/** What a phone or the simulator reports. */
export interface GpsReading {
    latitude: string;
    longitude: string;
    recorded_at: string;
    accuracy_meters: number;
}

export interface Rider {
    id: number;
    user_id: number;
    name: string;
    vehicle_type: VehicleType;
    is_online: boolean;
    availability_status: Availability;
    last_seen_at: string | null;
    created_at: string;
    updated_at: string;
    latest_location: LocationSample | null;
    current_delivery: { id: number; order_id: number; status: DeliveryStatus } | null;
}

export interface Place {
    address: string;
    latitude: string;
    longitude: string;
}

export type OfferStatus = "PENDING" | "ACCEPTED" | "REJECTED" | "EXPIRED" | "CANCELLED";

export interface Offer {
    id: string;
    delivery_id: number;
    order_id: number;
    /** Null once the offer is gone without having been accepted. */
    pickup: Place | null;
    dropoff: Place | null;
    delivery_status: DeliveryStatus;
    status: OfferStatus;
    pickup_distance_km: number;
    estimated_duration_seconds: number;
    offered_at: string;
    expires_at: string;
    remaining_seconds: number;
}

export type RiderAction =
    | "start-pickup"
    | "arrive-pickup"
    | "confirm-pickup"
    | "start-transit"
    | "arrive-dropoff"
    | "complete"
    | "report-exception"
    | "start-return"
    | "confirm-return";

export interface RiderDelivery {
    id: number;
    order_id: number;
    status: DeliveryStatus;
    pickup_address: string;
    pickup_latitude: string;
    pickup_longitude: string;
    dropoff_address: string;
    dropoff_latitude: string;
    dropoff_longitude: string;
    delivery_instructions: string;
    available_actions: RiderAction[];
    created_at: string;
    assigned_at: string | null;
    picked_up_at: string | null;
    delivered_at: string | null;
    cancelled_at: string | null;
    returned_at: string | null;
}

export interface RiderPerformance {
    rider_id: number;
    name: string;
    vehicle_type: VehicleType;
    is_online: boolean;
    availability_status: Availability;
    completed: number;
    delivery_seconds: number;
    offers: Record<"pending" | "accepted" | "rejected" | "expired" | "cancelled", number>;
}

export interface OwnPerformance {
    start: string;
    end: string;
    performance: RiderPerformance;
    days: { date: string; completed: number }[];
}

export type JobStatus =
    | "PENDING"
    | "SEARCHING"
    | "CANDIDATE_READY"
    | "WAITING_FOR_RESPONSE"
    | "RETRY_SCHEDULED"
    | "ASSIGNED"
    | "ESCALATED"
    | "CANCELLED";

export interface DispatchJob {
    id: number;
    delivery_id: number;
    order_id: number;
    delivery_status: DeliveryStatus;
    status: JobStatus;
    mode: "AUTOMATIC" | "MANUAL";
    attempt_count: number;
    next_retry_at: string | null;
    deadline_at: string;
    selected_rider_id: number | null;
    created_at: string;
    updated_at: string;
}

export interface JobOffer {
    id: string;
    status: OfferStatus;
    rider_id: number;
    rider_name: string;
    offered_at: string;
    expires_at: string;
    responded_at: string | null;
    rejection_reason: string;
}

export interface DispatchJobDetail {
    job: DispatchJob & {
        selected_rider: { id: number; name: string; estimated_pickup_minutes: number | null } | null;
    };
    last_intervention: {
        actor_id: number;
        action: string;
        previous_status: JobStatus;
        new_status: JobStatus;
        reason: string;
        created_at: string;
    } | null;
    offers: JobOffer[];
}

export type AttemptOutcome =
    | "RUNNING"
    | "CANDIDATE_READY"
    | "NO_CANDIDATES"
    | "ROUTING_UNAVAILABLE"
    | "OUTSIDE_SERVICE_AREA"
    | "LEASE_EXPIRED"
    | "DEADLINE_REACHED"
    | "CANCELLED"
    | "ERROR";

export interface DispatchAttempt {
    id: number;
    attempt_number: number;
    search_radius_km: number | null;
    search_history: { radius: number; candidates_found: number }[];
    candidates_found: number;
    selected_rider_id: number | null;
    outcome: AttemptOutcome;
    failure_reason: string;
    started_at: string;
    completed_at: string | null;
}

export interface RiderCandidate {
    rider_id: number;
    username: string;
    geographic_distance_km: number;
    distance_km: number;
    estimated_duration_seconds: number;
    estimated_duration_minutes: number;
}

export interface DeliveryActivity {
    id: number;
    order_id: number;
    delivery_id: number;
    previous_status: DeliveryStatus | null;
    new_status: DeliveryStatus;
    source: "RIDER" | "CUSTOMER" | "DISPATCHER" | "SYSTEM" | null;
    created_at: string;
}

export type ExceptionReason =
    | "RIDER_BREAKDOWN"
    | "CUSTOMER_UNAVAILABLE"
    | "UNSAFE_LOCATION"
    | "DAMAGED_PARCEL"
    | "PICKUP_UNAVAILABLE"
    | "OTHER";
export type ExceptionAction = "REDISPATCH" | "RESUME" | "RETURN" | "CANCEL";

export interface DeliveryException {
    id: number;
    delivery_id: number;
    order_id: number;
    reported_by_id: number;
    reported_by_name: string;
    reason_code: ExceptionReason;
    description: string;
    status_at_report: DeliveryStatus;
    resolution_status: "OPEN" | "RESOLVED";
    resolution_action: ExceptionAction | null;
    resolution_reason: string;
    resolved_by_id: number | null;
    reported_at: string;
    resolved_at: string | null;
    available_actions: ExceptionAction[];
}

export type NotificationCategory = "order" | "assignment" | "dispatch" | "delivery";

export interface Notification {
    id: number;
    event_id: string;
    event_type: string;
    category: NotificationCategory;
    title: string;
    message: string;
    order_id: number;
    delivery_id: number;
    occurred_at: string;
    read_at: string | null;
}

/** Divide seconds by count for an average. To combine several, add up both first. */
export interface SumAndCount {
    seconds: number;
    count: number;
}

export interface AnalyticsPipeline {
    pending_events: number;
    last_processed_at: string | null;
}

export interface AnalyticsOverview {
    generated_at: string;
    today: { date: string; orders: number; completed: number; cancelled: number };
    orders: { total: number; active: number; by_status: Record<DeliveryStatus, number> };
    riders: { available: number; reserved: number; busy: number; offline: number };
    jobs: Record<JobStatus, number>;
    dispatch_time: SumAndCount;
    delivery_time: SumAndCount;
    pipeline: AnalyticsPipeline;
}

export interface AnalyticsDay {
    date: string;
    orders: number;
    completed: number;
    cancelled: number;
    assignments: number;
    delivery_seconds: number;
    delivery_count: number;
    dispatch_seconds: number;
    dispatch_count: number;
    cohort_orders: number;
    cohort_delivered: number;
    cohort_closed: number;
    jobs: number;
    jobs_assigned: number;
    retries: number;
    escalations: number;
}

export interface DailyReport {
    start: string;
    end: string;
    days: AnalyticsDay[];
    statuses: Record<DeliveryStatus, number>;
    pipeline: AnalyticsPipeline;
}

export interface ActivityCell {
    /** Monday is 1. */
    weekday: number;
    hour: number;
    orders: number;
}

export interface RouteResponse {
    distance_km: number;
    estimated_duration_seconds: number;
    route_geometry: { type: "LineString"; coordinates: [number, number][] } | null;
}

export interface LiveTicket {
    ticket: string;
    websocket_path: string;
    expires_in: number;
    refresh_seconds: number;
}
