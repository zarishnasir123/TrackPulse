import { toast } from "sonner";

import { Panel } from "@/components/shared/page";
import { ErrorState } from "@/components/shared/states";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { VEHICLE_LABELS } from "@/features/delivery/status";
import { errorText } from "@/services/api-client";
import type { VehicleType } from "@/types/api";

import { useRider, useSetVehicle } from "./api";

const VEHICLES = ["BICYCLE", "MOTORCYCLE", "CAR"] as const;

export function VehiclePanel() {
    const rider = useRider();
    const save = useSetVehicle();
    return (
        <Panel title="Vehicle" bodyClassName="p-4">
            {rider.isPending ? <Skeleton className="h-9" /> : rider.isError ? (
                <ErrorState error={rider.error} onRetry={() => rider.refetch()} className="py-2" />
            ) : (
                <div className="space-y-1.5">
                    <Label htmlFor="vehicle">What do you drive?</Label>
                    <Select
                        value={rider.data.vehicle_type}
                        disabled={save.isPending}
                        onValueChange={(value) => save.mutate(value as VehicleType, {
                            onSuccess: () => toast.success("Your vehicle is saved"),
                            onError: (error) => toast.error("Your vehicle was not saved", { description: errorText(error) }),
                        })}
                    >
                        <SelectTrigger id="vehicle" className="w-full"><SelectValue placeholder="Choose a vehicle" /></SelectTrigger>
                        <SelectContent>
                            {VEHICLES.map((vehicle) => <SelectItem key={vehicle} value={vehicle}>{VEHICLE_LABELS[vehicle]}</SelectItem>)}
                        </SelectContent>
                    </Select>
                    <p className="text-xs text-muted-foreground">Customers and dispatchers see it next to your name.</p>
                </div>
            )}
        </Panel>
    );
}
