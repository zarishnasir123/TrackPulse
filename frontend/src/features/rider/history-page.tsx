import { History } from "lucide-react";
import { Link } from "react-router";

import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { FINISHED_STATUSES } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import { useListFilters } from "@/hooks/use-list-filters";
import { cn } from "@/lib/utils";
import type { RiderDelivery } from "@/types/api";
import { formatDuration, formatMoment } from "@/utils/format";

import { useRiderDeliveries } from "./api";

const PAGE_SIZE = 10;

function when({ assigned_at, delivered_at, cancelled_at, returned_at }: RiderDelivery) {
    const end = delivered_at ?? returned_at ?? cancelled_at;
    if (!end) {
        return assigned_at ? `Accepted ${formatMoment(assigned_at)}` : "";
    }
    const took = delivered_at && assigned_at ? ` · took ${formatDuration((Date.parse(delivered_at) - Date.parse(assigned_at)) / 1000)}` : "";
    return `${formatMoment(end)}${took}`;
}

export function Component() {
    const { page, change } = useListFilters();
    const deliveries = useRiderDeliveries(page, PAGE_SIZE);
    return (
        <Page title="History" description="All deliveries you have accepted, newest first." className="max-w-3xl">
            <Panel>
                {deliveries.isPending ? <ListSkeleton /> : null}
                {deliveries.isError ? <ErrorState error={deliveries.error} onRetry={() => deliveries.refetch()} /> : null}
                {deliveries.data?.count === 0 ? <EmptyState icon={History} title="No deliveries yet">Your first accepted offer starts this list.</EmptyState> : null}
                <ul className={cn("divide-y", deliveries.isPlaceholderData && "opacity-60")}>
                    {deliveries.data?.results.map((delivery) => (
                        <li key={delivery.id} className="space-y-3 p-4">
                            <div className="flex items-start justify-between gap-3">
                                <div>
                                    <p className="font-semibold">Order #{delivery.order_id}</p>
                                    <p className="text-xs text-muted-foreground">{when(delivery)}</p>
                                </div>
                                <DeliveryBadge status={delivery.status} />
                            </div>
                            <StopsList pickup={delivery.pickup_address} dropoff={delivery.dropoff_address} clamp />
                            {FINISHED_STATUSES.has(delivery.status) ? null : (
                                <Button asChild size="sm" variant="outline"><Link to="/rider/delivery">Continue</Link></Button>
                            )}
                        </li>
                    ))}
                </ul>
                {deliveries.data && deliveries.data.count > PAGE_SIZE ? (
                    <Pagination page={page} pageSize={PAGE_SIZE} count={deliveries.data.count} onPage={(next) => change({ page: next })} noun="deliveries" />
                ) : null}
            </Panel>
        </Page>
    );
}
