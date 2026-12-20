import { Flag, type LucideIcon, Package } from "lucide-react";

export type StopKind = "pickup" | "dropoff";

/** The same two symbols on every map and list, so that nobody has to learn them twice. */
export const STOPS: Record<StopKind, { label: string; icon: LucideIcon; style: string; tip: string }> = {
    pickup: { label: "Pickup", icon: Package, style: "bg-pickup text-pickup-foreground", tip: "border-t-pickup" },
    dropoff: { label: "Drop-off", icon: Flag, style: "bg-dropoff text-white", tip: "border-t-dropoff" },
};
