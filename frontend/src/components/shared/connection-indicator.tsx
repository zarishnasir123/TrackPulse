import { cn } from "@/lib/utils";
import type { LiveState } from "@/services/live-connection";

import { StatusDot } from "./status-badge";

const STATES: Record<LiveState, { label: string; tone: "success" | "warning" | "neutral" }> = {
    connecting: { label: "Connecting", tone: "neutral" },
    live: { label: "Live", tone: "success" },
    reconnecting: { label: "Reconnecting", tone: "warning" },
    refused: { label: "Not available", tone: "neutral" },
    closed: { label: "Off", tone: "neutral" },
};

/** Say with the title what is live, because a page can have more than one connection. */
export function ConnectionIndicator({ state, title, className }: { state: LiveState; title?: string; className?: string }) {
    const { label, tone } = STATES[state];
    return (
        <span
            role="status"
            title={title}
            className={cn("inline-flex h-7 items-center gap-2 rounded-md border bg-card px-2.5 text-xs font-medium", className)}
        >
            <StatusDot tone={tone} pulse={state === "live"} />
            {label}
        </span>
    );
}
