import { Activity } from "lucide-react";
import { Link } from "react-router";

import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { DELIVERY_STATUS, type Tone } from "@/features/delivery/status";
import { useNow } from "@/hooks/use-now";
import { cn } from "@/lib/utils";
import type { DeliveryActivity } from "@/types/api";
import { formatAgo, formatFullDate } from "@/utils/format";

import { useActivity } from "./api";

const ICON_TONES: Record<Tone, string> = {
    neutral: "bg-muted text-muted-foreground",
    info: "bg-info-soft text-info",
    primary: "bg-accent text-accent-foreground",
    warning: "bg-warning-soft text-warning",
    success: "bg-success-soft text-success",
    danger: "bg-danger-soft text-danger",
};

const BY: Record<NonNullable<DeliveryActivity["source"]>, string> = {
    RIDER: "by the rider", CUSTOMER: "by the customer", DISPATCHER: "by a dispatcher", SYSTEM: "automatically",
};

/** What has just happened in the whole operation, newest first. */
export function ActivityFeed({ size = 12 }: { size?: number }) {
    const activity = useActivity(size);
    useNow(15_000);
    if (activity.isPending) {
        return <ListSkeleton />;
    }
    if (activity.isError) {
        return <ErrorState error={activity.error} onRetry={() => activity.refetch()} />;
    }
    if (activity.data.length === 0) {
        return <EmptyState icon={Activity} title="Nothing has happened yet" className="py-10" />;
    }
    return (
        <ul className="divide-y">
            {activity.data.map(({ id, order_id, new_status, source, created_at }) => {
                const { label, past = label, icon: Icon, tone } = DELIVERY_STATUS[new_status];
                return (
                    <li key={id}>
                        <Link to={`/dispatch/orders/${order_id}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-muted/60 focus-visible:bg-muted focus-visible:outline-none">
                            <span className={cn("flex size-7 shrink-0 items-center justify-center rounded-md", ICON_TONES[tone])}>
                                <Icon className="size-3.5" aria-hidden="true" />
                            </span>
                            <span className="min-w-0 flex-1">
                                <span className="block truncate"><b className="font-medium">#{order_id}</b> {past.toLowerCase()}</span>
                                {source ? <span className="block truncate text-xs text-muted-foreground">{BY[source]}</span> : null}
                            </span>
                            <time dateTime={created_at} title={formatFullDate(created_at)} className="shrink-0 text-xs text-muted-foreground">{formatAgo(created_at)}</time>
                        </Link>
                    </li>
                );
            })}
        </ul>
    );
}
