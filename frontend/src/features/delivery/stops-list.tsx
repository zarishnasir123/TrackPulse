import { StopIcon } from "@/features/map/stop-icon";
import { cn } from "@/lib/utils";

/** Where a parcel comes from and where it goes. */
export function StopsList({ pickup, dropoff, clamp = false, className }: {
    pickup: string;
    dropoff: string;
    /** One line per address, for cards and tables. */
    clamp?: boolean;
    className?: string;
}) {
    return (
        <ul className={className}>
            {([["pickup", "Pickup", pickup], ["dropoff", "Drop-off", dropoff]] as const).map(([kind, label, address]) => (
                <li key={kind} className="relative flex items-start gap-3 pb-3 last:pb-0">
                    {kind === "pickup" ? (
                        <span className="absolute top-6 bottom-0 left-3 -translate-x-1/2 border-l-2 border-dotted border-input" aria-hidden="true" />
                    ) : null}
                    <StopIcon kind={kind} />
                    <div className="min-w-0 flex-1">
                        <p className="text-xs text-muted-foreground">{label}</p>
                        <p className={cn("font-medium", clamp ? "truncate" : "break-words")} title={clamp ? address : undefined}>{address}</p>
                    </div>
                </li>
            ))}
        </ul>
    );
}
