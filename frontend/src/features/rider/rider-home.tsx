import { format } from "date-fns";
import { ArrowRight, CircleCheckBig, ClipboardCheck, Timer } from "lucide-react";
import { Link } from "react-router";

import { MetricCard } from "@/components/shared/metric-card";
import { Page, Panel } from "@/components/shared/page";
import { ErrorState } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StopsList } from "@/features/delivery/stops-list";
import { average, formatDuration } from "@/utils/format";

import { useActiveDelivery, useOwnPerformance, useRider } from "./api";
import { AvailabilityCard } from "./availability-card";

export function Component() {
    const today = format(new Date(), "yyyy-MM-dd");
    const rider = useRider();
    const { data: delivery } = useActiveDelivery();
    const day = useOwnPerformance({ start: today, end: today });
    const numbers = day.data?.performance;
    const typical = numbers ? average({ seconds: numbers.delivery_seconds, count: numbers.completed }) : null;

    return (
        <Page title="Today" description={format(new Date(), "EEEE, d MMMM")} className="max-w-3xl">
            {delivery ? (
                <Panel title={`Order #${delivery.order_id}`} actions={<DeliveryBadge status={delivery.status} />} className="border-primary/40">
                    <div className="space-y-4 p-4">
                        <StopsList pickup={delivery.pickup_address} dropoff={delivery.dropoff_address} />
                        <Button asChild size="lg" className="h-12 w-full"><Link to="/rider/delivery">Continue the delivery <ArrowRight /></Link></Button>
                    </div>
                </Panel>
            ) : null}
            {rider.data ? <AvailabilityCard rider={rider.data} hasDelivery={Boolean(delivery)} /> : rider.isError ? (
                <Panel><ErrorState error={rider.error} onRetry={() => rider.refetch()} /></Panel>
            ) : <Skeleton className="h-44 rounded-lg" />}
            <div className="grid grid-cols-3 gap-3">
                <MetricCard label="Delivered" value={numbers?.completed} icon={CircleCheckBig} tone="success" loading={day.isPending} />
                <MetricCard label="Accepted" value={numbers?.offers.accepted} icon={ClipboardCheck} tone="primary" loading={day.isPending} />
                <MetricCard label="Average" value={typical === null ? "–" : formatDuration(typical)} icon={Timer} loading={day.isPending} />
            </div>
            {day.isError ? <p className="text-muted-foreground">Today's numbers can't be loaded right now.</p> : null}
        </Page>
    );
}
