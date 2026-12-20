import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router/dom";

import { Toaster } from "@/components/shared/toaster";
import { TooltipProvider } from "@/components/ui/tooltip";
import { router } from "@/routes/router";

import { queryClient } from "./query-client";

export function App() {
    return (
        <QueryClientProvider client={queryClient}>
            <TooltipProvider delayDuration={300}>
                <RouterProvider router={router} />
                <Toaster />
            </TooltipProvider>
        </QueryClientProvider>
    );
}
