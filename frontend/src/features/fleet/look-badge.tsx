import { cn } from "@/lib/utils";

import { LOOKS, type MarkerLook } from "./looks";

export function LookDot({ look, className }: { look: MarkerLook; className?: string }) {
    return <span className={cn("size-2.5 shrink-0 rounded-full", className)} style={{ backgroundColor: LOOKS[look].color }} aria-hidden="true" />;
}

export function LookBadge({ look }: { look: MarkerLook }) {
    return <span className="inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap"><LookDot look={look} /> {LOOKS[look].label}</span>;
}
