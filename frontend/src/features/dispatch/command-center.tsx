import {
    Ban, CircleAlert, CircleCheckBig, CirclePause, Clock3, Hourglass, Package, PowerOff, Radar, Timer, Truck, UserRoundCheck, Waypoints,
} from "lucide-react";
import { Link, useNavigate } from "react-router";

import { ConnectionIndicator } from "@/components/shared/connection-indicator";
import { MetricCard } from "@/components/shared/metric-card";
import { Page, Panel } from "@/components/shared/page";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { JobBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Freshness } from "@/features/analytics/freshness";
import { useSession } from "@/features/auth/session";
import { JOB_STATUSES } from "@/features/delivery/status";
import { FleetMap } from "@/features/fleet/fleet-map";
import { LookDot } from "@/features/fleet/look-badge";
import { type Look, LOOKS } from "@/features/fleet/looks";
import { useFleet } from "@/features/fleet/use-fleet";
import type { AnalyticsOverview } from "@/types/api";
import { average, formatDuration, plural } from "@/utils/format";

import { ActivityFeed } from "./activity-feed";
import { useJobs, useOverview } from "./api";
import { JobTiming } from "./job-timing";

const typical = (time: AnalyticsOverview["delivery_time"] | undefined) => {
    const seconds = time ? average(time) : null;
    return seconds === null ? "–" : formatDuration(seconds);
};

function Figures() {
    const overview = useOverview();
    const { data } = overview;
    const loading = overview.isPending;
    if (overview.isError && !data) {
        return <Panel><ErrorState error={overview.error} onRetry={() => overview.refetch()} className="py-6" /></Panel>;
    }
    const open = data ? JOB_STATUSES.filter((each) => !["ASSIGNED", "CANCELLED", "ESCALATED"].includes(each)).reduce((sum, each) => sum + data.jobs[each], 0) : 0;
    const escalated = data?.jobs.ESCALATED ?? 0;
    return (
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
            <MetricCard label="Active orders" value={data?.orders.active} hint={data ? `${data.orders.total.toLocaleString()} in total` : undefined} icon={Truck} tone="primary" to="/dispatch/orders?group=active" loading={loading} />
            <MetricCard label="Orders today" value={data?.today.orders} hint="Placed since midnight" icon={Package} loading={loading} />
            <MetricCard label="Delivered today" value={data?.today.completed} hint="Handed over" icon={CircleCheckBig} tone="success" loading={loading} />
            <MetricCard label="Cancelled today" value={data?.today.cancelled} hint="Before the pickup" icon={Ban} loading={loading} />
            <MetricCard label="Average delivery" value={typical(data?.delivery_time)} hint="Last 7 days" icon={Timer} loading={loading} />
            <MetricCard label="Average dispatch" value={typical(data?.dispatch_time)} hint="Last 7 days" icon={Clock3} loading={loading} />
            <MetricCard label="Available riders" value={data?.riders.available} hint="Free for an offer" icon={UserRoundCheck} tone="success" to="/dispatch/riders?state=AVAILABLE" loading={loading} />
            <MetricCard label="Reserved riders" value={data?.riders.reserved} hint="Deciding on an offer" icon={CirclePause} tone="warning" to="/dispatch/riders?state=RESERVED" loading={loading} />
            <MetricCard label="Busy riders" value={data?.riders.busy} hint="On a delivery" icon={Truck} tone="primary" to="/dispatch/riders?state=BUSY" loading={loading} />
            <MetricCard label="Offline riders" value={data?.riders.offline} hint="Not working now" icon={PowerOff} to="/dispatch/riders?state=OFFLINE" loading={loading} />
            <MetricCard label="Pending jobs" value={open} hint="Searching for a rider" icon={Hourglass} tone="info" to="/dispatch/jobs?view=open" loading={loading} />
            <MetricCard label="Escalated jobs" value={escalated} hint={escalated > 0 ? "Waiting for a dispatcher" : "Nothing to do"} icon={CircleAlert} tone={escalated > 0 ? "danger" : "neutral"} to="/dispatch/jobs?status=ESCALATED" loading={loading} className={escalated > 0 ? "border-danger/40" : undefined} />
        </div>
    );
}

function Queue() {
    const jobs = useJobs({ page: 1, page_size: 12, group: "open" });
    return (
        <Panel
            title="Dispatch queue" className="lg:h-[34rem]" bodyClassName="overflow-y-auto"
            actions={<Button variant="ghost" size="sm" asChild><Link to="/dispatch/jobs">All jobs</Link></Button>}
        >
            {jobs.isPending ? <ListSkeleton rows={4} /> : jobs.isError ? <ErrorState error={jobs.error} onRetry={() => jobs.refetch()} /> : jobs.data.count === 0 ? (
                <EmptyState icon={Waypoints} title="The queue is empty" className="py-10">Every order has a rider. New orders appear here on their own.</EmptyState>
            ) : (
                <ul className="divide-y">
                    {jobs.data.results.map((job) => (
                        <li key={job.id}>
                            <Link to={`/dispatch/jobs?view=open&job=${job.id}`} className="block space-y-1.5 px-4 py-3 hover:bg-muted/60 focus-visible:bg-muted focus-visible:outline-none">
                                <span className="flex items-center justify-between gap-2">
                                    <span className="font-medium">Order #{job.order_id}</span>
                                    <JobBadge status={job.status} />
                                </span>
                                <span className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                                    <span><JobTiming job={job} /></span>
                                    <span>{plural(job.attempt_count, "search", "searches")}</span>
                                </span>
                            </Link>
                        </li>
                    ))}
                </ul>
            )}
        </Panel>
    );
}

export function Component() {
    const navigate = useNavigate();
    const isDispatcher = useSession((state) => state.user!.role === "DISPATCHER");
    const { fleet, riders, connection } = useFleet();
    const present = (Object.keys(LOOKS) as (Look | "STALE")[]).flatMap((look) => {
        const count = riders.filter((rider) => rider.marker === look).length;
        return count > 0 ? [{ look, count }] : [];
    });

    return (
        <Page title="Command center" description="The whole operation, as it happens." actions={<Freshness />} className="max-w-none">
            <Figures />
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
                <Panel
                    title="Live fleet" className="overflow-hidden" bodyClassName="relative min-h-[26rem] lg:min-h-[30rem]"
                    actions={(
                        <>
                            <ConnectionIndicator state={connection} title="Positions update by themselves" />
                            <Button variant="outline" size="sm" asChild><Link to="/dispatch/fleet"><Radar /> Open the map</Link></Button>
                        </>
                    )}
                >
                    <div className="absolute inset-0">
                        <FleetMap fleet={fleet} riders={riders} onSelect={(id) => id === null || navigate(`/dispatch/fleet?rider=${id}`)} />
                    </div>
                    {present.length > 0 ? (
                        <ul className="pointer-events-none absolute top-3 left-3 flex max-w-[calc(100%-5rem)] flex-wrap gap-x-3 gap-y-1 rounded-md border bg-card/95 px-3 py-2 text-xs shadow-sm" aria-label="Riders on the map">
                            {present.map(({ look, count }) => (
                                <li key={look} className="flex items-center gap-1.5"><LookDot look={look} className="size-2" /> {LOOKS[look].label} <b className="font-semibold tabular-nums">{count}</b></li>
                            ))}
                        </ul>
                    ) : connection === "live" ? (
                        <p className="absolute inset-x-0 top-1/2 mx-auto w-fit -translate-y-1/2 rounded-md border bg-card px-3 py-2 shadow-sm">No rider is online right now.</p>
                    ) : null}
                </Panel>
                {isDispatcher ? <Queue /> : (
                    <Panel title="Recent activity" className="lg:h-[34rem]" bodyClassName="overflow-y-auto"><ActivityFeed size={20} /></Panel>
                )}
            </div>
            {isDispatcher ? <Panel title="Recent activity"><ActivityFeed size={10} /></Panel> : null}
        </Page>
    );
}
