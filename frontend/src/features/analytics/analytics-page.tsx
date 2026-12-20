import { Ban, CircleCheckBig, Clock3, Package, Percent, Timer } from "lucide-react";
import { useMemo } from "react";

import { ChartPanel } from "@/components/charts/chart-panel";
import { useChartTheme } from "@/components/charts/theme";
import { MetricCard } from "@/components/shared/metric-card";
import { Page, Panel } from "@/components/shared/page";
import { PeriodPicker, usePeriod } from "@/components/shared/period-picker";
import { ErrorState } from "@/components/shared/states";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useDaily, useOrderActivity, useRiderFigures } from "@/features/dispatch/api";
import type { RiderPerformance } from "@/types/api";
import { average, formatDuration, formatPercent } from "@/utils/format";

import { bucketsOf, type Numbers, periodBefore, sumOf } from "./buckets";
import { Delta } from "./delta";
import { Freshness } from "./freshness";
import {
    activityOption, answersOption, jobsOption, ordersOption, retriesOption, ridersOption, statusGroups, statusOption, successOption, timeOption, WEEKDAYS,
} from "./options";

const MOST_RIDERS = 12;

const share = ({ cohort_delivered, cohort_closed }: Numbers) => (cohort_closed === 0 ? null : cohort_delivered / cohort_closed);
const deliveryTime = (numbers: Numbers) => average({ seconds: numbers.delivery_seconds, count: numbers.delivery_count });
const dispatchTime = (numbers: Numbers) => average({ seconds: numbers.dispatch_seconds, count: numbers.dispatch_count });
const spoken = (seconds: number | null) => (seconds === null ? "–" : formatDuration(seconds));
const answered = ({ offers }: RiderPerformance) => offers.accepted + offers.rejected + offers.expired;

export function Component() {
    const [period, setPeriod] = usePeriod();
    const theme = useChartTheme();
    const daily = useDaily(period);
    const before = useDaily(periodBefore(period));
    const riders = useRiderFigures(period);
    const activity = useOrderActivity(period);

    const { buckets, weekly } = useMemo(() => bucketsOf(daily.data?.days ?? []), [daily.data]);
    // Two bars side by side need room, so this chart changes to weeks much earlier.
    const coarse = useMemo(() => bucketsOf(daily.data?.days ?? [], 14), [daily.data]);
    const total = useMemo(() => sumOf(daily.data?.days ?? []), [daily.data]);
    const earlier = useMemo(() => (before.data && !before.isPlaceholderData ? sumOf(before.data.days) : null), [before.data, before.isPlaceholderData]);
    const groups = useMemo(() => (daily.data ? statusGroups(daily.data.statuses) : null), [daily.data]);
    const busiest = useMemo(
        () => [...(riders.data ?? [])].filter((rider) => rider.completed > 0 || answered(rider) > 0).sort((a, b) => b.completed - a.completed).slice(0, MOST_RIDERS),
        [riders.data],
    );
    const unit = weekly ? "week" : "day";
    const days = { loading: daily.isPending, error: daily.data ? null : daily.error, onRetry: () => void daily.refetch(), stale: daily.isPlaceholderData };
    const people = {
        loading: riders.isPending, error: riders.data ? null : riders.error, onRetry: () => void riders.refetch(), stale: riders.isPlaceholderData,
        empty: busiest.length === 0, height: busiest.length > 8 ? "h-96" : "h-72",
    };

    return (
        <Page title="Analytics" description="How the operation performed, counted from the delivery events." className="max-w-[1600px]">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <PeriodPicker period={period} onChange={setPeriod} />
                <Freshness />
            </div>
            {daily.isError && !daily.data ? <Panel><ErrorState error={daily.error} onRetry={() => daily.refetch()} /></Panel> : (
                <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
                    <MetricCard label="Orders placed" value={total.orders.toLocaleString()} icon={Package} loading={daily.isPending} hint={<Delta now={total.orders} before={earlier && earlier.orders} better="more" />} />
                    <MetricCard label="Delivered" value={total.completed.toLocaleString()} icon={CircleCheckBig} loading={daily.isPending} hint={<Delta now={total.completed} before={earlier && earlier.completed} better="more" />} />
                    <MetricCard label="Cancelled" value={total.cancelled.toLocaleString()} icon={Ban} loading={daily.isPending} hint={<Delta now={total.cancelled} before={earlier && earlier.cancelled} better="less" />} />
                    <MetricCard label="Success rate" value={formatPercent(total.cohort_delivered, total.cohort_closed)} icon={Percent} loading={daily.isPending} hint={<Delta now={share(total)} before={earlier && share(earlier)} better="more" points />} />
                    <MetricCard label="Average delivery" value={spoken(deliveryTime(total))} icon={Timer} loading={daily.isPending} hint={<Delta now={deliveryTime(total)} before={earlier && deliveryTime(earlier)} better="less" />} />
                    <MetricCard label="Average dispatch" value={spoken(dispatchTime(total))} icon={Clock3} loading={daily.isPending} hint={<Delta now={dispatchTime(total)} before={earlier && dispatchTime(earlier)} better="less" />} />
                </div>
            )}

            <section className="grid gap-4 xl:grid-cols-3" aria-label="Orders">
                <ChartPanel
                    {...days} className="xl:col-span-2" height="h-72" title="Orders" description={`Placed, delivered and cancelled per ${unit}`}
                    label={`${total.orders} orders placed, ${total.completed} delivered, ${total.cancelled} cancelled.`}
                    empty={total.orders + total.completed + total.cancelled === 0} option={useMemo(() => ordersOption(theme, buckets), [theme, buckets])}
                    table={{ head: ["Date", "Placed", "Delivered", "Cancelled"], rows: buckets.map((b) => [b.label, b.orders, b.completed, b.cancelled]) }}
                />
                <ChartPanel
                    {...days} height="h-72" title="Where these orders are now" description="All orders placed in the chosen days"
                    label={(groups ?? []).map((group) => `${group.name}: ${group.value}`).join(", ")} empty={!groups || groups.every((group) => group.value === 0)}
                    option={useMemo(() => (groups ? statusOption(theme, groups) : {}), [theme, groups])}
                    table={{ head: ["State", "Orders", "Share"], rows: (groups ?? []).map((group) => [group.name, group.value, formatPercent(group.value, total.cohort_orders)]) }}
                />
                <ChartPanel
                    {...days} title="Success rate" description={`Delivered, of the finished orders placed on a ${unit}`}
                    label={`${formatPercent(total.cohort_delivered, total.cohort_closed)} of the finished orders were delivered.`} empty={total.cohort_closed === 0}
                    option={useMemo(() => successOption(theme, buckets), [theme, buckets])}
                    table={{ head: ["Placed", "Finished", "Delivered", "Rate"], rows: buckets.map((b) => [b.label, b.cohort_closed, b.cohort_delivered, formatPercent(b.cohort_delivered, b.cohort_closed)]) }}
                />
                <ChartPanel
                    {...days} title="Delivery time" description="From acceptance to the door, on average"
                    label={`A delivery took ${spoken(deliveryTime(total))} on average.`} empty={total.delivery_count === 0}
                    option={useMemo(() => timeOption(theme, buckets, "delivery", deliveryTime(total)), [theme, buckets, total])}
                    table={{ head: ["Date", "Deliveries", "Average"], rows: buckets.map((b) => [b.label, b.delivery_count, spoken(deliveryTime(b))]) }}
                />
                <ChartPanel
                    title="When orders come in" description="Orders per weekday and hour" height="h-64" loading={activity.isPending} error={activity.data ? null : activity.error}
                    onRetry={() => void activity.refetch()} stale={activity.isPlaceholderData} empty={(activity.data ?? []).length === 0}
                    label="Number of orders for every hour of the week." option={useMemo(() => activityOption(theme, activity.data ?? []), [theme, activity.data])}
                    table={{
                        head: ["Weekday", "Busiest hour", "Orders"],
                        rows: WEEKDAYS.map((day, index) => {
                            const hours = (activity.data ?? []).filter((cell) => cell.weekday === index + 1);
                            const top = hours.reduce<(typeof hours)[number] | null>((best, cell) => (best && best.orders >= cell.orders ? best : cell), null);
                            return [day, top ? `${String(top.hour).padStart(2, "0")}:00` : "–", hours.reduce((sum, cell) => sum + cell.orders, 0)];
                        }),
                    }}
                />
            </section>

            <section className="grid gap-4 xl:grid-cols-3" aria-label="Dispatch">
                <ChartPanel
                    {...days} title="Dispatch results" description={`Jobs started per ${unit}`} label={`${total.jobs_assigned} of ${total.jobs} dispatch jobs found a rider.`}
                    empty={total.jobs === 0} option={useMemo(() => jobsOption(theme, buckets), [theme, buckets])}
                    table={{ head: ["Date", "Jobs", "Assigned", "Not assigned"], rows: buckets.map((b) => [b.label, b.jobs, b.jobs_assigned, b.jobs - b.jobs_assigned]) }}
                />
                <ChartPanel
                    {...days} title="Retries and escalations" description={`Per ${coarse.weekly ? "week" : "day"}`} label={`${total.retries} repeated searches and ${total.escalations} escalated jobs.`}
                    empty={total.jobs === 0} option={useMemo(() => retriesOption(theme, coarse.buckets), [theme, coarse])}
                    table={{ head: ["Date", "Repeated searches", "Escalated"], rows: coarse.buckets.map((b) => [b.label, b.retries, b.escalations]) }}
                />
                <ChartPanel
                    {...days} title="Dispatch time" description="From the order to the acceptance, on average" label={`It took ${spoken(dispatchTime(total))} on average until a rider accepted.`}
                    empty={total.dispatch_count === 0} option={useMemo(() => timeOption(theme, buckets, "dispatch", dispatchTime(total)), [theme, buckets, total])}
                    table={{ head: ["Date", "Accepted", "Average"], rows: buckets.map((b) => [b.label, b.dispatch_count, spoken(dispatchTime(b))]) }}
                />
            </section>

            <section className="grid gap-4 xl:grid-cols-2" aria-label="Riders">
                <ChartPanel
                    {...people} title="Deliveries per rider" description="Delivered in the chosen days" label={busiest.map((rider) => `${rider.name}: ${rider.completed}`).join(", ")}
                    option={useMemo(() => ridersOption(theme, busiest), [theme, busiest])}
                    table={{ head: ["Rider", "Delivered"], rows: busiest.map((rider) => [rider.name, rider.completed]) }}
                />
                <ChartPanel
                    {...people} title="Answers to offers" description="Accepted, rejected and expired offers per rider"
                    label={busiest.map((rider) => `${rider.name}: ${rider.offers.accepted} accepted, ${rider.offers.rejected} rejected, ${rider.offers.expired} expired`).join("; ")}
                    option={useMemo(() => answersOption(theme, busiest), [theme, busiest])}
                    table={{ head: ["Rider", "Accepted", "Rejected", "Expired"], rows: busiest.map((rider) => [rider.name, rider.offers.accepted, rider.offers.rejected, rider.offers.expired]) }}
                />
                {busiest.length > 0 ? (
                    <Panel title="Rider comparison" className="xl:col-span-2">
                        <Table>
                            <TableHeader>
                                <TableRow className="hover:bg-transparent">
                                    {["Rider", "Delivered", "Average time", "Offers answered", "Acceptance rate"].map((head, index) => (
                                        <TableHead key={head} className={`h-9 px-4 text-xs font-medium text-muted-foreground ${index > 0 ? "text-right" : ""}`}>{head}</TableHead>
                                    ))}
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {busiest.map((rider) => (
                                    <TableRow key={rider.rider_id}>
                                        <TableCell className="px-4 font-medium">{rider.name}</TableCell>
                                        <TableCell className="px-4 text-right tabular-nums">{rider.completed}</TableCell>
                                        <TableCell className="px-4 text-right tabular-nums">{spoken(average({ seconds: rider.delivery_seconds, count: rider.completed }))}</TableCell>
                                        <TableCell className="px-4 text-right tabular-nums">{answered(rider)}</TableCell>
                                        <TableCell className="px-4 text-right tabular-nums">{formatPercent(rider.offers.accepted, answered(rider))}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </Panel>
                ) : null}
            </section>
        </Page>
    );
}
