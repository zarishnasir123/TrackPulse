import { cn } from "@/lib/utils";

import { type StopKind, STOPS } from "./stops";

export function StopIcon({ kind, className }: { kind: StopKind; className?: string }) {
    const { icon: Icon, style } = STOPS[kind];
    return (
        <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-full", style, className)} aria-hidden="true">
            <Icon className="size-3.5" />
        </span>
    );
}
