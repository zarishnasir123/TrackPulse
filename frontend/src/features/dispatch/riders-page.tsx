import { createColumnHelper } from "@tanstack/react-table";
import { Map as MapIcon, Users } from "lucide-react";
import { Link } from "react-router";

import { DataTable } from "@/components/shared/data-table";
import { FilterSelect } from "@/components/shared/filter-select";
import { ListError } from "@/components/shared/list-error";
import { Fact, Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { PeriodPicker, usePeriod } from "@/components/shared/period-picker";
import { SearchInput } from "@/components/shared/search-input";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { AvailabilityBadge, DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { RiderLine } from "@/features/delivery/rider-line";
import { AVAILABILITY, VEHICLE_LABELS } from "@/features/delivery/status";
import { useListFilters } from "@/hooks/use-list-filters";
import { useNow } from "@/hooks/use-now";
import type { Availability, Rider, RiderPerformance } from "@/types/api";
import { average, formatAgo, formatDuration, formatFullDate, formatMoment, formatPercent } from "@/utils/format";

import { useDispatchOrders, useRiderFigures, useRiders } from "./api";

const PAGE_SIZE = 20;
const STATES = ["AVAILABLE", "RESERVED", "BUSY", "OFFLINE"] as const;

type Row = Rider & { figures?: RiderPerformance };

/** Offers that were withdrawn say nothing about the rider, so they do not count. */
const answered = ({ offers }: RiderPerformance) => offers.accepted + offers.rejected + offers.expired;
const acceptance = (figures: RiderPerformance) => formatPercent(figures.offers.accepted, answered(figures));
const typicalTime = ({ delivery_seconds, completed }: RiderPerformance) => {
    const seconds = average({ seconds: delivery_seconds, count: completed });
    return seconds === null ? "–" : formatDuration(seconds);
};

function LastPosition({ rider }: { rider: Rider }) {
    useNow(15_000);
    const at = rider.latest_location?.recorded_at;
    return at ? <time dateTime={at} title={formatFullDate(at)} className="whitespace-nowrap">{formatAgo(at)}</time> : <span className="text-muted-foreground">never</span>;
}

const column = createColumnHelper<Row>();
const numeric = { className: "text-right tabular-nums" };
const columns = [
    column.accessor("name", { header: "Rider", cell: ({ row }) => <RiderLine rider={row.original} /> }),
    column.display({
        id: "availability", header: "Availability",
        cell: ({ row: { original } }) => <AvailabilityBadge online={original.is_online} availability={original.availability_status} />,
    }),
    column.accessor("current_delivery", {
        header: "Current delivery",
        cell: ({ getValue }) => {
            const delivery = getValue();
            return delivery ? (
                <span className="flex flex-wrap items-center gap-2"><span className="tabular-nums">#{delivery.order_id}</span> <DeliveryBadge status={delivery.status} /></span>
            ) : <span className="text-muted-foreground">–</span>;
        },
    }),
    column.display({ id: "gps", header: "Last position", cell: ({ row }) => <LastPosition rider={row.original} /> }),
    column.display({ id: "completed", header: "Delivered", meta: numeric, cell: ({ row }) => row.original.figures?.completed ?? "–" }),
    column.display({
        id: "acceptance", header: "Accepted offers", meta: { className: "hidden text-right tabular-nums lg:table-cell" },
        cell: ({ row: { original: { figures } } }) => (figures ? acceptance(figures) : "–"),
    }),
    column.display({
        id: "time", header: "Average time", meta: { className: "hidden text-right tabular-nums lg:table-cell" },
        cell: ({ row: { original: { figures } } }) => (figures ? typicalTime(figures) : "–"),
    }),
];

function RiderSheet({ rider, onClose }: { rider: Row | null; onClose: () => void }) {
    const recent = useDispatchOrders({ page: 1, page_size: 8, status: "ALL", rider_id: rider?.id }, rider !== null);
    return (
        <Sheet open={rider !== null} onOpenChange={(open) => open || onClose()}>
            <SheetContent className="w-full gap-0 overflow-y-auto bg-card p-0 sm:max-w-md">
                <SheetTitle className="sr-only">{rider?.name}</SheetTitle>
                <SheetDescription className="sr-only">Availability, performance and deliveries of this rider</SheetDescription>
                {rider ? (
                    <>
                        <div className="space-y-4 p-5">
                            <RiderLine rider={rider} />
                            <dl className="grid grid-cols-2 gap-4">
                                <Fact label="Availability"><AvailabilityBadge online={rider.is_online} availability={rider.availability_status} /></Fact>
                                <Fact label="Vehicle">{VEHICLE_LABELS[rider.vehicle_type]}</Fact>
                                <Fact label="Last position"><LastPosition rider={rider} /></Fact>
                                <Fact label="With TrackPulse since">{formatFullDate(rider.created_at)}</Fact>
                            </dl>
                            {rider.is_online ? (
                                <Button asChild variant="outline" className="w-full"><Link to={`/dispatch/fleet?rider=${rider.id}`}><MapIcon /> Show on the live map</Link></Button>
                            ) : null}
                        </div>
                        {rider.figures ? (
                            <section className="border-t p-5">
                                <h3 className="mb-3 font-semibold">In the chosen days</h3>
                                <dl className="grid grid-cols-3 gap-4">
                                    <Fact label="Delivered">{rider.figures.completed}</Fact>
                                    <Fact label="Average time">{typicalTime(rider.figures)}</Fact>
                                    <Fact label="Acceptance">{acceptance(rider.figures)}</Fact>
                                    <Fact label="Accepted">{rider.figures.offers.accepted}</Fact>
                                    <Fact label="Rejected">{rider.figures.offers.rejected}</Fact>
                                    <Fact label="Expired">{rider.figures.offers.expired}</Fact>
                                </dl>
                            </section>
                        ) : null}
                        <section className="border-t">
                            <h3 className="px-5 pt-5 pb-2 font-semibold">Latest deliveries</h3>
                            {recent.isPending ? <ListSkeleton rows={3} /> : recent.isError ? <ErrorState error={recent.error} onRetry={() => recent.refetch()} className="py-6" /> : (
                                <ul className="divide-y">
                                    {recent.data.results.map((order) => (
                                        <li key={order.id}>
                                            <Link to={`/dispatch/orders/${order.id}`} className="flex items-center justify-between gap-3 px-5 py-2.5 hover:bg-muted/60">
                                                <span className="min-w-0">
                                                    <span className="block font-medium">#{order.id}</span>
                                                    <span className="block truncate text-xs text-muted-foreground">{formatMoment(order.created_at)} · {order.dropoff_address}</span>
                                                </span>
                                                <DeliveryBadge status={order.delivery.status} />
                                            </Link>
                                        </li>
                                    ))}
                                    {recent.data.count === 0 ? <li className="px-5 pb-5 text-muted-foreground">No deliveries yet.</li> : null}
                                </ul>
                            )}
                        </section>
                    </>
                ) : null}
            </SheetContent>
        </Sheet>
    );
}

export function Component() {
    const { page, get, change } = useListFilters();
    const [period, setPeriod] = usePeriod();
    const search = get("search");
    const state = STATES.find((each) => each === get("state"));
    const riders = useRiders({
        page, page_size: PAGE_SIZE, search: search || undefined,
        is_online: state === undefined ? undefined : state === "OFFLINE" ? "false" : "true",
        availability_status: state === undefined || state === "OFFLINE" ? undefined : (state as Availability),
    });
    const figures = useRiderFigures(period);
    const rows: Row[] = (riders.data?.results ?? []).map((rider) => ({ ...rider, figures: figures.data?.find((each) => each.rider_id === rider.id) }));
    const selected = rows.find((rider) => rider.id === Number(get("rider"))) ?? null;

    return (
        <Page title="Riders" description="Who is working, and how it goes." actions={<PeriodPicker period={period} onChange={setPeriod} />}>
            <Panel
                toolbar={<SearchInput value={search} onSearch={(text) => change({ search: text })} label="Search by name" />}
                actions={(
                    <FilterSelect
                        label="Availability" anyLabel="All riders" value={state ?? ""} onChange={(value) => change({ state: value })}
                        options={STATES.map((value) => ({ value, label: AVAILABILITY[value].label }))}
                    />
                )}
            >
                {riders.isError ? <ListError error={riders.error} onRetry={() => riders.refetch()} onFirstPage={() => change({ page: 1 })} /> : (
                    <DataTable
                        columns={columns} rows={rows} rowKey={(rider) => rider.id} loading={riders.isPending} stale={riders.isPlaceholderData}
                        onOpen={(rider) => change({ rider: rider.id, page })} openLabel={(rider) => `Open rider ${rider.name}`}
                        empty={<EmptyState icon={Users} title={search || state ? "No rider matches" : "No riders yet"}>Administrators create the accounts of riders.</EmptyState>}
                    />
                )}
                {riders.data && riders.data.count > 0 ? (
                    <Pagination page={page} pageSize={PAGE_SIZE} count={riders.data.count} onPage={(next) => change({ page: next })} noun="riders" />
                ) : null}
            </Panel>
            <RiderSheet rider={selected} onClose={() => change({ rider: null, page })} />
        </Page>
    );
}
