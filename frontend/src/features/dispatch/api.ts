import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { queryClient } from "@/app/query-client";
import type { Period } from "@/components/shared/period-picker";
import { http } from "@/services/api-client";
import { keys } from "@/services/query-keys";
import type {
    ActivityCell, AnalyticsOverview, Availability, DailyReport, DeliveryActivity, DeliveryException, DeliveryStatus, DispatchAttempt,
    DispatchJob, DispatchJobDetail, ExceptionAction, JobStatus, Order, Page, Rider, RiderCandidate, RiderPerformance, VehicleType,
} from "@/types/api";

// Live messages announce most changes. The steps of a search send none, so the queue also asks regularly.
const QUEUE_REFRESH_MS = 8000;
const SLOW_REFRESH_MS = 60_000;

export interface DispatchOrderFilters {
    page: number;
    page_size: number;
    status?: DeliveryStatus | "ALL";
    group?: "active" | "finished";
    search?: string;
    rider_id?: number;
    customer_id?: number;
    created_from?: string;
    created_to?: string;
    ordering?: string;
}

export function useDispatchOrders(filters: DispatchOrderFilters, enabled = true) {
    return useQuery({
        queryKey: keys.dispatchOrderList(filters),
        queryFn: async ({ signal }) => (await http.get<Page<Order>>("/api/dispatch/orders/", { params: filters, signal })).data,
        placeholderData: keepPreviousData,
        enabled,
    });
}

export function useDispatchOrder(id: number | null) {
    return useQuery({
        queryKey: keys.dispatchOrder(id ?? 0),
        queryFn: async ({ signal }) =>
            (await http.get<{ order: Order; dispatch_job_ids: number[] }>(`/api/dispatch/orders/${id}/`, { signal })).data,
        enabled: id !== null && id > 0,
    });
}

export function useActivity(page_size: number) {
    return useQuery({
        queryKey: [...keys.activity, page_size],
        queryFn: async ({ signal }) =>
            (await http.get<Page<DeliveryActivity>>("/api/dispatch/activity/", { params: { page_size }, signal })).data.results,
        refetchInterval: SLOW_REFRESH_MS,
    });
}

export interface JobFilters {
    page: number;
    page_size: number;
    status?: JobStatus;
    group?: "open";
    order_id?: number;
}

export function useJobs(filters: JobFilters, enabled = true) {
    return useQuery({
        queryKey: keys.jobList(filters),
        queryFn: async ({ signal }) => (await http.get<Page<DispatchJob>>("/api/dispatch/jobs/", { params: filters, signal })).data,
        placeholderData: keepPreviousData,
        refetchInterval: QUEUE_REFRESH_MS,
        enabled,
    });
}

export function useJob(id: number | null) {
    return useQuery({
        queryKey: keys.job(id ?? 0),
        queryFn: async ({ signal }) => (await http.get<DispatchJobDetail>(`/api/dispatch/jobs/${id}/`, { signal })).data,
        enabled: id !== null,
        refetchInterval: QUEUE_REFRESH_MS,
    });
}

export function useJobAttempts(id: number | null) {
    return useQuery({
        queryKey: keys.jobAttempts(id ?? 0),
        queryFn: async ({ signal }) =>
            (await http.get<Page<DispatchAttempt>>(`/api/dispatch/jobs/${id}/attempts/`, { params: { page_size: 100 }, signal })).data.results,
        enabled: id !== null,
        refetchInterval: QUEUE_REFRESH_MS,
    });
}

/** The riders who could take a delivery right now. It calculates real routes, so it is only asked on demand. */
export function useCandidates(deliveryId: number, enabled: boolean) {
    return useQuery({
        queryKey: keys.candidates(deliveryId),
        queryFn: async ({ signal }) => (await http.get<{ search_radius_km: number | null; candidates: RiderCandidate[] }>(
            `/api/dispatch/deliveries/${deliveryId}/candidates/`, { signal, timeout: 40_000 },
        )).data,
        enabled,
        staleTime: 0,
        gcTime: 0,
    });
}

export async function retryJob(jobId: number, reason: string) {
    try {
        await http.post(`/api/dispatch/jobs/${jobId}/retry/`, { reason });
    } finally {
        await queryClient.invalidateQueries({ queryKey: keys.jobs });
        void queryClient.invalidateQueries({ queryKey: keys.overview });
    }
}

export interface RiderFilters {
    page: number;
    page_size: number;
    search?: string;
    is_online?: "true" | "false";
    availability_status?: Availability;
    vehicle_type?: Exclude<VehicleType, "">;
}

export function useRiders(filters: RiderFilters) {
    return useQuery({
        queryKey: keys.riderList(filters),
        queryFn: async ({ signal }) => (await http.get<Page<Rider>>("/api/dispatch/riders/", { params: filters, signal })).data,
        placeholderData: keepPreviousData,
        refetchInterval: SLOW_REFRESH_MS,
    });
}

export interface ExceptionFilters {
    page: number;
    page_size: number;
    status: "OPEN" | "RESOLVED" | "ALL";
}

export function useExceptions(filters: ExceptionFilters, enabled = true) {
    return useQuery({
        queryKey: keys.exceptionList(filters),
        queryFn: async ({ signal }) =>
            (await http.get<Page<DeliveryException>>("/api/dispatcher/delivery-exceptions/", { params: filters, signal })).data,
        placeholderData: keepPreviousData,
        refetchInterval: SLOW_REFRESH_MS,
        enabled,
    });
}

export async function resolveException(id: number, action: ExceptionAction, reason: string) {
    try {
        await http.post(`/api/dispatcher/exceptions/${id}/resolve/`, { action, reason });
    } finally {
        await queryClient.invalidateQueries({ queryKey: keys.dispatch });
        void queryClient.invalidateQueries({ queryKey: keys.overview });
    }
}

export function useOverview() {
    return useQuery({
        queryKey: keys.overview,
        queryFn: async ({ signal }) => (await http.get<AnalyticsOverview>("/api/analytics/overview/", { signal })).data,
        refetchInterval: SLOW_REFRESH_MS,
    });
}

export function useDaily(period: Period, enabled = true) {
    return useQuery({
        queryKey: keys.daily(period),
        queryFn: async ({ signal }) => (await http.get<DailyReport>("/api/analytics/daily/", { params: period, signal })).data,
        placeholderData: keepPreviousData,
        enabled,
    });
}

export function useRiderFigures(period: Period) {
    return useQuery({
        queryKey: keys.riderFigures(period),
        queryFn: async ({ signal }) =>
            (await http.get<{ riders: RiderPerformance[] }>("/api/analytics/riders/", { params: period, signal })).data.riders,
        placeholderData: keepPreviousData,
    });
}

export function useOrderActivity(period: Period) {
    return useQuery({
        queryKey: keys.orderActivity(period),
        queryFn: async ({ signal }) =>
            (await http.get<{ cells: ActivityCell[] }>("/api/analytics/activity/", { params: period, signal })).data.cells,
        placeholderData: keepPreviousData,
    });
}
