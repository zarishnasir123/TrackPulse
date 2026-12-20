import type { ColumnDef } from "@tanstack/react-table";
import { PackageSearch } from "lucide-react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router";

import { DataTable } from "@/components/shared/data-table";
import { FilterSelect } from "@/components/shared/filter-select";
import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { SearchInput } from "@/components/shared/search-input";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { DELIVERY_STATUS } from "@/features/delivery/status";
import { useListFilters } from "@/hooks/use-list-filters";
import type { DeliveryStatus, Order } from "@/types/api";

import { type OrderGroup, useOrders } from "./api";

const PAGE_SIZE = 15;

/** The table behind "My orders" and "Delivery history". */
export function OrdersList({ title, description, actions, columns, statuses, group, empty }: {
    title: string;
    description: string;
    actions?: ReactNode;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    columns: ColumnDef<Order, any>[];
    statuses: DeliveryStatus[];
    group?: OrderGroup;
    empty: ReactNode;
}) {
    const navigate = useNavigate();
    const { page, get, change } = useListFilters();
    const search = get("search");
    const status = statuses.find((each) => each === get("status"));
    const orders = useOrders({ page, page_size: PAGE_SIZE, group, status, search: search || undefined });
    const filtered = Boolean(search || status);

    return (
        <Page title={title} description={description} actions={actions}>
            <Panel
                toolbar={<SearchInput value={search} onSearch={(text) => change({ search: text })} label="Search by number or address" className="sm:w-72" />}
                actions={(
                    <FilterSelect
                        label="Status" anyLabel="All statuses" value={status ?? ""} onChange={(value) => change({ status: value })}
                        options={statuses.map((value) => ({ value, label: DELIVERY_STATUS[value].label }))}
                    />
                )}
            >
                {orders.isError ? <ErrorState error={orders.error} onRetry={() => orders.refetch()} /> : (
                    <DataTable
                        columns={columns} rows={orders.data?.results ?? []} rowKey={(order) => order.id}
                        loading={orders.isPending} stale={orders.isPlaceholderData}
                        onOpen={(order) => navigate(`/customer/orders/${order.id}`)} openLabel={(order) => `Open order ${order.id}`}
                        empty={filtered ? (
                            <EmptyState
                                icon={PackageSearch} title="No order matches"
                                action={<Button variant="outline" size="sm" onClick={() => change({ search: null, status: null })}>Clear the filters</Button>}
                            />
                        ) : empty}
                    />
                )}
                {orders.data && orders.data.count > 0 ? (
                    <Pagination page={page} pageSize={PAGE_SIZE} count={orders.data.count} onPage={(next) => change({ page: next })} noun="orders" />
                ) : null}
            </Panel>
        </Page>
    );
}
