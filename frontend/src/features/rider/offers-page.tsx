import { ClipboardList } from "lucide-react";

import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { OfferBadge } from "@/components/shared/status-badge";
import { useListFilters } from "@/hooks/use-list-filters";
import { cn } from "@/lib/utils";
import { formatDistance, formatDuration, formatMoment } from "@/utils/format";

import { useOffers } from "./api";

const PAGE_SIZE = 15;

export function Component() {
    const { page, change } = useListFilters();
    const offers = useOffers(page, PAGE_SIZE);
    return (
        <Page title="Offers" description="Every delivery that was offered to you. New ones pop up on their own." className="max-w-3xl">
            <Panel>
                {offers.isPending ? <ListSkeleton /> : null}
                {offers.isError ? <ErrorState error={offers.error} onRetry={() => offers.refetch()} /> : null}
                {offers.data?.count === 0 ? (
                    <EmptyState icon={ClipboardList} title="No offers yet">Go online, and you get an offer when you are the nearest free rider.</EmptyState>
                ) : null}
                <ul className={cn("divide-y", offers.isPlaceholderData && "opacity-60")}>
                    {offers.data?.results.map((offer) => (
                        <li key={offer.id} className="flex items-start justify-between gap-3 px-4 py-3">
                            <div className="min-w-0">
                                <p className="font-medium">Order #{offer.order_id}</p>
                                {offer.dropoff ? <p className="truncate text-muted-foreground">to {offer.dropoff.address}</p> : null}
                                <p className="text-xs text-muted-foreground">
                                    {formatMoment(offer.offered_at)} · pickup {formatDistance(offer.pickup_distance_km)} away, about {formatDuration(Math.max(60, offer.estimated_duration_seconds))}
                                </p>
                            </div>
                            <OfferBadge status={offer.status} />
                        </li>
                    ))}
                </ul>
                {offers.data && offers.data.count > PAGE_SIZE ? (
                    <Pagination page={page} pageSize={PAGE_SIZE} count={offers.data.count} onPage={(next) => change({ page: next })} noun="offers" />
                ) : null}
            </Panel>
        </Page>
    );
}
