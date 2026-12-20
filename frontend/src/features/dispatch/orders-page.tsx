import { createColumnHelper } from "@tanstack/react-table";
import { PackageSearch, X } from "lucide-react";
import { useNavigate } from "react-router";

import { DataTable } from "@/components/shared/data-table";
import { FilterSelect } from "@/components/shared/filter-select";
import { ListError } from "@/components/shared/list-error";
import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { SearchInput } from "@/components/shared/search-input";
import { EmptyState } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DELIVERY_STATUS, DELIVERY_STATUSES } from "@/features/delivery/status";
import { useListFilters } from "@/hooks/use-list-filters";
import type { Order } from "@/types/api";
import { formatMoment } from "@/utils/format";

import { useDispatchOrders, useRiders } from "./api";

const PAGE_SIZE = 20;
const SORTABLE = ["created_at", "status", "customer"];
const column = createColumnHelper<Order>();

export function Component() {
    const navigate = useNavigate();
    const { page, get, change } = useListFilters();
    const group = (["active", "finished"] as const).find((each) => each === get("group"));
    const status = DELIVERY_STATUSES.find((each) => each === get("status"));
    const riderId = Number(get("rider")) || undefined;
    const customerId = Number(get("customer")) || undefined;
    const ordering = SORTABLE.includes(get("ordering").replace(/^-/, "")) ? get("ordering") : "-created_at";
    const search = get("search");
    const [from, to] = [get("from"), get("to")];
    const orders = useDispatchOrders({
        page, page_size: PAGE_SIZE, group: status ? undefined : group, status: status ?? "ALL", search: search || undefined,
        rider_id: riderId, customer_id: customerId, created_from: from || undefined, created_to: to || undefined, ordering,
    });
    const riders = useRiders({ page: 1, page_size: 100 });
    const customerName = orders.data?.results.find((order) => order.customer_id === customerId)?.customer_name;
    const filtered = Boolean(group || status || riderId || customerId || search || from || to);
    const clear = () => change({ group: null, status: null, rider: null, customer: null, search: null, from: null, to: null });

    const columns = [
        column.accessor("id", { header: "Order", cell: ({ getValue }) => <span className="font-medium tabular-nums">#{getValue()}</span> }),
        column.accessor("delivery.status", { id: "status", header: "Status", cell: ({ getValue }) => <DeliveryBadge status={getValue()} /> }),
        column.accessor("customer_name", {
            id: "customer", header: "Customer",
            cell: ({ getValue, row }) => (
                <button
                    type="button" title="Show only the orders of this customer"
                    className="rounded-sm underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    onClick={(event) => {
                        event.stopPropagation();
                        change({ customer: row.original.customer_id });
                    }}
                >
                    {getValue()}
                </button>
            ),
        }),
        column.display({
            id: "route", header: "Route", meta: { className: "hidden md:table-cell" },
            cell: ({ row: { original } }) => (
                <div className="max-w-64 xl:max-w-md">
                    <p className="truncate" title={original.dropoff_address}>{original.dropoff_address}</p>
                    <p className="truncate text-xs text-muted-foreground" title={original.pickup_address}>from {original.pickup_address}</p>
                </div>
            ),
        }),
        column.accessor((order) => order.delivery.assigned_rider?.name, {
            id: "rider", header: "Rider", cell: ({ getValue }) => getValue() ?? <span className="text-muted-foreground">–</span>,
        }),
        column.accessor("created_at", {
            header: "Placed", cell: ({ getValue }) => <time dateTime={getValue()} className="whitespace-nowrap">{formatMoment(getValue())}</time>,
        }),
    ];

    return (
        <Page title="Orders" description="Every order of every customer.">
            <Panel>
                <div className="flex flex-wrap items-center gap-2 border-b p-3">
                    <SearchInput value={search} onSearch={(text) => change({ search: text })} label="Search by number or address" />
                    <FilterSelect
                        label="Group" anyLabel="Active and finished" value={group ?? ""} onChange={(value) => change({ group: value, status: null })}
                        options={[{ value: "active", label: "Active" }, { value: "finished", label: "Finished" }]}
                    />
                    <FilterSelect
                        label="Status" anyLabel="All statuses" value={status ?? ""} onChange={(value) => change({ status: value, group: null })}
                        options={DELIVERY_STATUSES.map((value) => ({ value, label: DELIVERY_STATUS[value].label }))}
                    />
                    <FilterSelect
                        label="Rider" anyLabel="All riders" value={riderId ? String(riderId) : ""} onChange={(value) => change({ rider: value })}
                        options={(riders.data?.results ?? []).map((rider) => ({ value: String(rider.id), label: rider.name }))}
                    />
                    <div className="flex items-center gap-1.5 text-muted-foreground">
                        <Input type="date" aria-label="Placed from" value={from} max={to || undefined} onChange={(event) => change({ from: event.target.value })} className="h-9 w-36 bg-card" />
                        <span aria-hidden="true">–</span>
                        <Input type="date" aria-label="Placed until" value={to} min={from || undefined} onChange={(event) => change({ to: event.target.value })} className="h-9 w-36 bg-card" />
                    </div>
                    {customerId ? <Button variant="secondary" size="sm" onClick={() => change({ customer: null })}>{customerName ?? `Customer ${customerId}`} <X /></Button> : null}
                    {filtered ? <Button variant="ghost" size="sm" onClick={clear}>Clear all</Button> : null}
                </div>
                {orders.isError ? <ListError error={orders.error} onRetry={() => orders.refetch()} onFirstPage={() => change({ page: 1 })} /> : (
                    <DataTable
                        columns={columns} rows={orders.data?.results ?? []} rowKey={(order) => order.id} loading={orders.isPending} stale={orders.isPlaceholderData}
                        sortable={SORTABLE} ordering={ordering} onOrdering={(next) => change({ ordering: next === "-created_at" ? null : next })}
                        onOpen={(order) => navigate(`/dispatch/orders/${order.id}`)} openLabel={(order) => `Open order ${order.id}`}
                        empty={(
                            <EmptyState
                                icon={PackageSearch} title={filtered ? "No order matches" : "No orders yet"}
                                action={filtered ? <Button variant="outline" size="sm" onClick={clear}>Clear the filters</Button> : undefined}
                            />
                        )}
                    />
                )}
                {orders.data && orders.data.count > 0 ? (
                    <Pagination page={page} pageSize={PAGE_SIZE} count={orders.data.count} onPage={(next) => change({ page: next })} noun="orders" />
                ) : null}
            </Panel>
        </Page>
    );
}
