import { MapPinned } from "lucide-react";
import { lazy, Suspense } from "react";
import { Link, useParams } from "react-router";

import { Fact, Page, Panel } from "@/components/shared/page";
import { NotFound } from "@/components/shared/page-crash";
import { ErrorState, ListSkeleton } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { RiderLine } from "@/features/delivery/rider-line";
import { DELIVERY_STATUS, FINISHED_STATUSES } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import { Timeline } from "@/features/delivery/timeline";
import { ApiError } from "@/services/api-client";
import { formatDuration, formatFullDate } from "@/utils/format";

import { useOrder } from "./api";
import { CancelOrder } from "./cancel-order";
import { HandoverCode } from "./handover-code";

const OrderMap = lazy(() => import("./order-map"));

export function Component() {
    const id = Number(useParams().orderId);
    const { data: order, error, isPending, refetch } = useOrder(id);

    if (error instanceof ApiError && error.status === 404 || !(id > 0)) {
        return <NotFound />;
    }
    if (error && !order) {
        return <ErrorState error={error} onRetry={() => refetch()} className="py-24" />;
    }
    if (isPending || !order) {
        return <ListSkeleton className="p-6" rows={7} />;
    }
    const { delivery } = order;
    const finished = FINISHED_STATUSES.has(delivery.status);

    return (
        <Page
            title={`Order #${order.id}`}
            description={`Placed ${formatFullDate(order.created_at)}`}
            actions={(
                <>
                    {delivery.can_cancel ? <CancelOrder order={order} /> : null}
                    {finished ? null : <Button asChild><Link to="track"><MapPinned /> Track live</Link></Button>}
                </>
            )}
        >
            <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_22rem]">
                <div className="space-y-5">
                    <Panel className="overflow-hidden">
                        <div className="h-72 sm:h-80">
                            <Suspense fallback={<Skeleton className="size-full rounded-none" />}><OrderMap order={order} /></Suspense>
                        </div>
                        <StopsList pickup={order.pickup_address} dropoff={order.dropoff_address} className="border-t p-4" />
                    </Panel>
                    <Panel title="Parcel" bodyClassName="p-4">
                        <dl className="grid gap-4 sm:grid-cols-2">
                            <Fact label="Contents">{order.description || <span className="font-normal text-muted-foreground">Not described</span>}</Fact>
                            <Fact label="Instructions for the rider">
                                {order.delivery_instructions || <span className="font-normal text-muted-foreground">None</span>}
                            </Fact>
                            {delivery.delivered_at ? (
                                <Fact label="From order to door">
                                    {formatDuration((Date.parse(delivery.delivered_at) - Date.parse(order.created_at)) / 1000)}
                                </Fact>
                            ) : null}
                        </dl>
                    </Panel>
                </div>
                <div className="space-y-5">
                    {delivery.status === "ARRIVED_AT_DROPOFF" ? <HandoverCode deliveryId={delivery.id} /> : null}
                    <Panel title="Status" actions={<DeliveryBadge status={delivery.status} />} bodyClassName="space-y-4 p-4">
                        <p className="text-muted-foreground">{DELIVERY_STATUS[delivery.status].detail}</p>
                        <Timeline steps={delivery.status_history ?? []} />
                    </Panel>
                    {delivery.assigned_rider ? <Panel title="Rider" bodyClassName="p-4"><RiderLine rider={delivery.assigned_rider} /></Panel> : null}
                </div>
            </div>
        </Page>
    );
}
