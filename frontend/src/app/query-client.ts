import { QueryClient } from "@tanstack/react-query";

import { ApiError } from "@/services/api-client";

export const queryClient = new QueryClient({
    defaultOptions: {
        queries: {
            staleTime: 15_000,
            gcTime: 5 * 60_000,
            // Reading again is harmless, but only worth it if the server may recover.
            retry: (failures, error) => failures < 2 && error instanceof ApiError && error.isTemporary,
            retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
        },
        // An action could have worked even if its answer got lost, so it is never sent again by itself.
        mutations: { retry: false },
    },
});
