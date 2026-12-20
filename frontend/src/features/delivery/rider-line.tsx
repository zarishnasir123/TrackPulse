import type { ReactNode } from "react";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import type { RiderSummary } from "@/types/api";
import { initials } from "@/utils/format";

import { VEHICLE_LABELS } from "./status";

export function RiderLine({ rider, children }: { rider: Pick<RiderSummary, "name" | "vehicle_type">; children?: ReactNode }) {
    return (
        <div className="flex min-w-0 items-center gap-3">
            <Avatar className="size-9">
                <AvatarFallback className="bg-accent text-xs font-semibold text-accent-foreground">
                    {initials(rider.name)}
                </AvatarFallback>
            </Avatar>
            <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{rider.name}</p>
                <p className="truncate text-xs text-muted-foreground">{children ?? VEHICLE_LABELS[rider.vehicle_type]}</p>
            </div>
        </div>
    );
}
