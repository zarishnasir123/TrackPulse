import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";

import { queryClient } from "@/app/query-client";
import { http } from "@/services/api-client";
import { keys } from "@/services/query-keys";
import type { DeliveryStatus, HandoverCode, NewOrder, Order, OrderSummary, Page } from "@/types/api";

export type OrderGroup = "active" | "finished";

export interface OrderFilters {
    page: number;
    page_size: number;
    group?: OrderGroup;
    status?: DeliveryStatus;
    search?: string;
}

/** Notifications keep orders current. Asking now and then covers the steps that send none. */
const ACTIVE_REFRESH_MS = 15_000;

export function useOrders(filters: OrderFilters) {
    return useQuery({
        queryKey: keys.orderList(filters),
        queryFn: async ({ signal }) => (await http.get<Page<Order>>("/api/orders/", { params: filters, signal })).data,
        placeholderData: keepPreviousData,
        refetchInterval: ({ state }) => filters.group === "active" && state.data?.count ? ACTIVE_REFRESH_MS : false,
    });
}

export function useOrderSummary() {
    return useQuery({
        queryKey: keys.orderSummary,
        queryFn: async ({ signal }) => (await http.get<OrderSummary>("/api/orders/summary/", { signal })).data,
    });
}

export function useOrder(id: number) {
    return useQuery({
        queryKey: keys.order(id),
        queryFn: async ({ signal }) => (await http.get<{ order: Order }>(`/api/orders/${id}/`, { signal })).data.order,
        enabled: Number.isInteger(id) && id > 0,
    });
}

export function usePlaceOrder() {
    return useMutation({
        mutationFn: async (order: NewOrder) => (await http.post<{ order: Order }>("/api/orders/", order)).data.order,
        onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.orders }),
    });
}

export async function cancelDelivery(deliveryId: number, reason: string) {
    try {
        await http.post(`/api/customer/deliveries/${deliveryId}/cancel/`, { reason });
    } finally {
        // Also after a refusal: something has changed then, and the page should show it.
        await queryClient.invalidateQueries({ queryKey: keys.orders });
    }
}

/**
 * Get a new code for the handover. Every call makes the previous code useless.
 * The code must stay in the component that shows it. It does not belong into a cache or a log.
 */
export async function requestHandoverCode(deliveryId: number) {
    const { data } = await http.post<{ verification: HandoverCode }>(`/api/customer/deliveries/${deliveryId}/verification/generate/`);
    return data.verification;
}
