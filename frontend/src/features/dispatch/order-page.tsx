import { Map as MapIcon, Waypoints } from "lucide-react";
import { lazy, Suspense } from "react";
import { Link, useParams } from "react-router";

import { Fact, Page, Panel } from "@/components/shared/page";
import { NotFound } from "@/components/shared/page-crash";
import { ErrorState, ListSkeleton } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/auth/session";
import { RiderLine } from "@/features/delivery/rider-line";
import { DELIVERY_STATUS, FINISHED_STATUSES } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import { Timeline } from "@/features/delivery/timeline";
import { ApiError } from "@/services/api-client";
import { formatDuration, formatFullDate } from "@/utils/format";

import { useDispatchOrder } from "./api";

const OrderMap = lazy(() => import("@/features/orders/order-map"));

const between = (from: string | null, to: string | null) => (from && to ? formatDuration((Date.parse(to) - Date.parse(from)) / 1000) : "–");

export function Component() {
    const id = Number(useParams().orderId);
    const isDispatcher = useSession((state) => state.user!.role === "DISPATCHER");
    const { data, error, refetch } = useDispatchOrder(id > 0 ? id : null);

    if (!(id > 0) || (error instanceof ApiError && error.status === 404)) {
        return <NotFound />;
    }
    if (!data) {
        return error ? <ErrorState error={error} onRetry={() => refetch()} className="py-24" /> : <ListSkeleton className="p-6" rows={7} />;
    }
    const { order, dispatch_job_ids } = data;
    const { delivery } = order;
    const rider = delivery.assigned_rider;

    return (
        <Page
            title={`Order #${order.id}`}
            description={`Placed by ${order.customer_name}, ${formatFullDate(order.created_at)}`}
            actions={(
                <>
                    {isDispatcher && dispatch_job_ids[0] ? (
                        <Button variant="outline" asChild><Link to={`/dispatch/jobs?order=${order.id}&job=${dispatch_job_ids[0]}`}><Waypoints /> Dispatch job</Link></Button>
                    ) : null}
                    {rider && !FINISHED_STATUSES.has(delivery.status) ? (
                        <Button asChild><Link to={`/dispatch/fleet?rider=${rider.id}`}><MapIcon /> Show on the live map</Link></Button>
                    ) : null}
                </>
            )}
        >
            <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_22rem]">
                <div className="space-y-5">
                    <Panel className="overflow-hidden">
                        <div className="h-72 sm:h-80"><Suspense fallback={<Skeleton className="size-full rounded-none" />}><OrderMap order={order} /></Suspense></div>
                        <StopsList pickup={order.pickup_address} dropoff={order.dropoff_address} className="border-t p-4" />
                    </Panel>
                    <Panel title="Details" bodyClassName="p-4">
                        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
                            <Fact label="Delivery number">{delivery.id}</Fact>
                            <Fact label="Until a rider accepted">{between(order.created_at, delivery.assigned_at)}</Fact>
                            <Fact label="From acceptance to door">{between(delivery.assigned_at, delivery.delivered_at)}</Fact>
                            <Fact label="Contents" className="col-span-full">{order.description || "Not described"}</Fact>
                            <Fact label="Instructions for the rider" className="col-span-full">{order.delivery_instructions || "None"}</Fact>
                        </dl>
                    </Panel>
                </div>
                <div className="space-y-5">
                    <Panel title="Status" actions={<DeliveryBadge status={delivery.status} />} bodyClassName="space-y-4 p-4">
                        {delivery.status === "DELIVERY_EXCEPTION" && isDispatcher ? (
                            <Button asChild variant="destructive" className="w-full"><Link to="/dispatch/exceptions">Decide how it goes on</Link></Button>
                        ) : <p className="text-muted-foreground">{DELIVERY_STATUS[delivery.status].detail}</p>}
                        <Timeline steps={delivery.status_history ?? []} />
                    </Panel>
                    {rider ? <Panel title="Rider" bodyClassName="p-4"><RiderLine rider={rider} /></Panel> : null}
                </div>
            </div>
        </Page>
    );
}
