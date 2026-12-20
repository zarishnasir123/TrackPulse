import { createColumnHelper } from "@tanstack/react-table";
import { Waypoints } from "lucide-react";

import { DataTable } from "@/components/shared/data-table";
import { FilterSelect } from "@/components/shared/filter-select";
import { ListError } from "@/components/shared/list-error";
import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { Segmented } from "@/components/shared/segmented";
import { EmptyState } from "@/components/shared/states";
import { JobBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { DELIVERY_STATUS, JOB_STATUS, JOB_STATUSES } from "@/features/delivery/status";
import { useListFilters } from "@/hooks/use-list-filters";
import type { DispatchJob } from "@/types/api";
import { formatMoment } from "@/utils/format";

import { useJobs, useOverview } from "./api";
import { JobSheet } from "./job-sheet";
import { JobTiming } from "./job-timing";

const PAGE_SIZE = 20;
const column = createColumnHelper<DispatchJob>();

const columns = [
    column.accessor("id", { header: "Job", cell: ({ getValue }) => <span className="font-medium tabular-nums">{getValue()}</span> }),
    column.accessor("order_id", { header: "Order", cell: ({ getValue }) => <span className="tabular-nums">#{getValue()}</span> }),
    column.accessor("status", { header: "State", cell: ({ getValue }) => <JobBadge status={getValue()} /> }),
    column.display({ id: "timing", header: "Timing", cell: ({ row }) => <span className="whitespace-nowrap"><JobTiming job={row.original} /></span> }),
    column.accessor("attempt_count", { header: "Searches", cell: ({ getValue }) => <span className="tabular-nums">{getValue()}</span> }),
    column.accessor("mode", {
        header: "Started by", cell: ({ getValue }) => (getValue() === "MANUAL" ? "Dispatcher" : "System"), meta: { className: "hidden lg:table-cell" },
    }),
    column.accessor("delivery_status", {
        header: "Delivery", cell: ({ getValue }) => <span className="text-muted-foreground">{DELIVERY_STATUS[getValue()].label}</span>,
        meta: { className: "hidden md:table-cell" },
    }),
    column.accessor("created_at", {
        header: "Created", cell: ({ getValue }) => <time dateTime={getValue()} className="whitespace-nowrap">{formatMoment(getValue())}</time>,
        meta: { className: "hidden md:table-cell" },
    }),
];

export function Component() {
    const { page, get, change } = useListFilters();
    const view = get("view") === "open" ? "open" : "all";
    const status = JOB_STATUSES.find((each) => each === get("status"));
    const orderId = Number(get("order")) || undefined;
    const jobs = useJobs({ page, page_size: PAGE_SIZE, status, group: view === "open" ? "open" : undefined, order_id: orderId });
    const { data: overview } = useOverview();
    const escalated = overview?.jobs.ESCALATED ?? 0;
    const openJobs = overview ? JOB_STATUSES.filter((each) => each !== "ASSIGNED" && each !== "CANCELLED").reduce((sum, each) => sum + overview.jobs[each], 0) : null;
    const selected = Number(get("job")) || null;
    const filtered = Boolean(status || orderId || view === "open");

    return (
        <Page
            title="Dispatch queue"
            description="How the system finds a rider for every order, search by search."
            actions={escalated > 0 ? (
                <Button variant="destructive" size="sm" onClick={() => change({ status: "ESCALATED", view: null, order: null })}>{escalated} escalated</Button>
            ) : null}
        >
            <Panel
                toolbar={(
                    <Segmented
                        label="Jobs" value={view} onChange={(value) => change({ view: value === "open" ? "open" : null, status: null })}
                        options={[{ value: "all", label: "All jobs" }, { value: "open", label: openJobs === null ? "Open" : `Open (${openJobs})` }]}
                    />
                )}
                actions={(
                    <>
                        {orderId ? <Button variant="secondary" size="sm" onClick={() => change({ order: null })}>Order #{orderId} ×</Button> : null}
                        <FilterSelect
                            label="State" anyLabel="All states" value={status ?? ""} onChange={(value) => change({ status: value, view: null })}
                            options={JOB_STATUSES.map((value) => ({ value, label: JOB_STATUS[value].label }))}
                        />
                    </>
                )}
            >
                {jobs.isError ? <ListError error={jobs.error} onRetry={() => jobs.refetch()} onFirstPage={() => change({ page: 1 })} /> : (
                    <DataTable
                        columns={columns} rows={jobs.data?.results ?? []} rowKey={(job) => job.id} loading={jobs.isPending} stale={jobs.isPlaceholderData}
                        onOpen={(job) => change({ job: job.id, page })} openLabel={(job) => `Open dispatch job ${job.id}`}
                        empty={(
                            <EmptyState icon={Waypoints} title={filtered ? "No job matches" : "No dispatch jobs yet"}>
                                {filtered ? "Nothing is waiting here right now." : "Every new order starts one."}
                            </EmptyState>
                        )}
                    />
                )}
                {jobs.data && jobs.data.count > 0 ? (
                    <Pagination page={page} pageSize={PAGE_SIZE} count={jobs.data.count} onPage={(next) => change({ page: next })} noun="jobs" />
                ) : null}
            </Panel>
            <JobSheet jobId={selected} onClose={() => change({ job: null, page })} />
        </Page>
    );
}
