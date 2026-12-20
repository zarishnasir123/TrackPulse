import { PackagePlus, Truck } from "lucide-react";
import { Link } from "react-router";

import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useListFilters } from "@/hooks/use-list-filters";
import { plural } from "@/utils/format";

import { useOrders } from "./api";
import { OrderCard } from "./order-card";

const PAGE_SIZE = 12;

export function Component() {
    const { page, change } = useListFilters();
    const orders = useOrders({ page, page_size: PAGE_SIZE, group: "active" });

    return (
        <Page
            title="Active deliveries"
            description={orders.data ? `${plural(orders.data.count, "delivery", "deliveries")} not finished yet` : "Everything that is not finished yet"}
            actions={<Button asChild><Link to="/customer/new"><PackagePlus /> New order</Link></Button>}
        >
            {orders.isPending ? (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                    {[0, 1, 2].map((card) => <Skeleton key={card} className="h-72 rounded-lg" />)}
                </div>
            ) : orders.isError ? (
                <Panel><ErrorState error={orders.error} onRetry={() => orders.refetch()} /></Panel>
            ) : orders.data.count === 0 ? (
                <Panel><EmptyState icon={Truck} title="Nothing is on the way">Finished deliveries are in your delivery history.</EmptyState></Panel>
            ) : (
                <>
                    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                        {orders.data.results.map((order) => <OrderCard key={order.id} order={order} />)}
                    </div>
                    {orders.data.count > PAGE_SIZE ? (
                        <Panel><Pagination page={page} pageSize={PAGE_SIZE} count={orders.data.count} onPage={(next) => change({ page: next })} noun="deliveries" /></Panel>
                    ) : null}
                </>
            )}
        </Page>
    );
}
