import { cn } from "@/lib/utils";
import type { Delivery } from "@/types/api";

import { DELIVERY_STATUS, progressOf } from "./status";

const PHASES = ["Ordered", "Rider assigned", "Picked up", "Delivered"];
/** Which share of the main steps has to be done for each phase. */
const PHASE_STARTS = [0, 1 / 7, 4 / 7, 1];

/** Four phases are enough for an overview. The timeline has every step. */
export function PhaseBar({ delivery, className }: {
    delivery: Pick<Delivery, "status" | "picked_up_at" | "assigned_at">;
    className?: string;
}) {
    const { status, picked_up_at, assigned_at } = delivery;
    const progress = progressOf(status);
    const reached = progress === null
        ? (picked_up_at ? 2 : assigned_at ? 1 : 0)
        : PHASE_STARTS.findLastIndex((start) => progress >= start - 0.001);
    const onTheWay = progress !== null;

    return (
        <ol className={cn("grid grid-cols-4 gap-1.5", className)} aria-label={`Progress: ${DELIVERY_STATUS[status].label}`}>
            {PHASES.map((phase, index) => (
                <li key={phase} className="min-w-0">
                    <span className="block h-1 overflow-hidden rounded-full bg-muted">
                        <span className={cn(
                            "block h-full rounded-full transition-[width] duration-500",
                            onTheWay ? "bg-primary" : "bg-warning",
                            index <= reached ? "w-full" : "w-0",
                        )} />
                    </span>
                    <span className={cn(
                        "mt-1.5 block truncate text-[11px]", index <= reached ? "font-medium" : "text-muted-foreground",
                    )}>
                        {phase}
                    </span>
                </li>
            ))}
        </ol>
    );
}
