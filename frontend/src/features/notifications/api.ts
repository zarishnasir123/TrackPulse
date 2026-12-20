import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";

import { queryClient } from "@/app/query-client";
import { http } from "@/services/api-client";
import { keys } from "@/services/query-keys";
import type { Notification, NotificationCategory, Page } from "@/types/api";

export interface NotificationFilters {
    page: number;
    page_size: number;
    unread?: boolean;
    category?: NotificationCategory;
}

export function useNotifications(filters: NotificationFilters, enabled = true) {
    return useQuery({
        queryKey: keys.notificationList(filters),
        queryFn: async ({ signal }) =>
            (await http.get<Page<Notification>>("/api/notifications/", { params: filters, signal })).data,
        placeholderData: keepPreviousData,
        enabled,
    });
}

export function useUnreadCount() {
    return useQuery({
        queryKey: keys.unread,
        queryFn: async ({ signal }) =>
            (await http.get<{ unread_count: number }>("/api/notifications/unread-count/", { signal })).data.unread_count,
        // The live connection keeps this number current.
        staleTime: 60_000,
    });
}

function accept({ unread_count }: { unread_count: number }) {
    queryClient.setQueryData(keys.unread, unread_count);
    return queryClient.invalidateQueries({ queryKey: ["notifications", "list"] });
}

export function useMarkRead() {
    return useMutation({
        mutationFn: async (id: number) =>
            (await http.post<{ unread_count: number }>(`/api/notifications/${id}/read/`)).data,
        onSuccess: accept,
    });
}

/** Mark everything up to the newest shown notification. What arrives in the meantime stays unread. */
export function useMarkAllRead() {
    return useMutation({
        mutationFn: async (newestId: number) =>
            (await http.post<{ unread_count: number }>("/api/notifications/read-all/", { up_to_id: newestId })).data,
        onSuccess: accept,
    });
}
