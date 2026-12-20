import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";

import { queryClient } from "@/app/query-client";
import type { Period } from "@/components/shared/period-picker";
import { http } from "@/services/api-client";
import { keys } from "@/services/query-keys";
import type {
    ExceptionReason, GpsReading, Offer, OwnPerformance, Page, Rider, RiderAction, RiderDelivery, VehicleType,
} from "@/types/api";

// A push message announces offers and changes. These questions cover the case that it got lost.
const OFFER_POLL_MS = 5000;
const DELIVERY_POLL_MS = 8000;

export function useRider() {
    return useQuery({
        queryKey: keys.riderProfile,
        queryFn: async ({ signal }) => (await http.get<{ rider: Rider }>("/api/riders/me/", { signal })).data.rider,
        refetchInterval: 30_000,
    });
}

const keepRider = ({ data }: { data: { rider: Rider } }) => {
    queryClient.setQueryData(keys.riderProfile, data.rider);
    return data.rider;
};

export const setOnline = async (online: boolean) =>
    keepRider(await http.post<{ rider: Rider }>(`/api/riders/me/${online ? "go-online" : "go-offline"}/`));

export function useSetVehicle() {
    return useMutation({
        mutationFn: async (vehicle_type: VehicleType) =>
            keepRider(await http.patch<{ rider: Rider }>("/api/riders/me/", { vehicle_type })),
    });
}

export interface OpenOffer extends Offer {
    /** When it ends, by this device's clock. The device and the server may disagree about the time. */
    deadline: number;
}

export function useActiveOffer(enabled: boolean) {
    return useQuery({
        queryKey: keys.activeOffer,
        queryFn: async ({ signal }): Promise<OpenOffer | null> => {
            const { offer } = (await http.get<{ offer: Offer | null }>("/api/riders/offers/active/", { signal })).data;
            return offer && { ...offer, deadline: Date.now() + offer.remaining_seconds * 1000 };
        },
        enabled,
        refetchInterval: OFFER_POLL_MS,
        staleTime: 0,
    });
}

/** The answer to an offer changes everything on the rider's pages. */
async function answer(offerId: string, decision: "accept" | "reject", body?: { reason: string }) {
    try {
        await http.post(`/api/riders/offers/${offerId}/${decision}/`, body);
    } finally {
        await queryClient.invalidateQueries({ queryKey: keys.rider });
    }
}

export const acceptOffer = (offerId: string) => answer(offerId, "accept");
export const rejectOffer = (offerId: string, reason: string) => answer(offerId, "reject", { reason });

export function useOffers(page: number, page_size: number) {
    return useQuery({
        queryKey: keys.offers(page),
        queryFn: async ({ signal }) => (await http.get<Page<Offer>>("/api/riders/offers/", { params: { page, page_size }, signal })).data,
        placeholderData: keepPreviousData,
    });
}

export function useActiveDelivery() {
    return useQuery({
        queryKey: keys.activeDelivery,
        queryFn: async ({ signal }) =>
            (await http.get<{ delivery: RiderDelivery | null }>("/api/rider/deliveries/active/", { signal })).data.delivery,
        refetchInterval: ({ state }) => (state.data ? DELIVERY_POLL_MS : false),
    });
}

export function useRiderDeliveries(page: number, page_size: number) {
    return useQuery({
        queryKey: keys.riderDeliveries(page),
        queryFn: async ({ signal }) =>
            (await http.get<Page<RiderDelivery>>("/api/rider/deliveries/", { params: { page, page_size }, signal })).data,
        placeholderData: keepPreviousData,
    });
}

export interface ActionDetails extends Partial<GpsReading> {
    otp?: string;
    handover_confirmed?: true;
    reason_code?: ExceptionReason;
    description?: string;
}

/** Report one step of a delivery. The server decides whether it is allowed. */
export async function reportStep(deliveryId: number, action: RiderAction, details?: ActionDetails) {
    try {
        const { data } = await http.post<{ delivery: RiderDelivery }>(`/api/rider/deliveries/${deliveryId}/${action}/`, details);
        return data.delivery;
    } finally {
        // After a refusal the page may show an old state, so ask again in any case.
        await queryClient.invalidateQueries({ queryKey: keys.rider });
    }
}

export function useOwnPerformance(period: Period) {
    return useQuery({
        queryKey: keys.riderPerformance(period),
        queryFn: async ({ signal }) => (await http.get<OwnPerformance>("/api/riders/me/performance/", { params: period, signal })).data,
        placeholderData: keepPreviousData,
    });
}
