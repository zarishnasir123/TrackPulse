import { Ban, CircleCheckBig, Package, PackagePlus, Truck } from "lucide-react";
import { lazy, Suspense } from "react";
import { Link, useNavigate } from "react-router";

import { DataTable } from "@/components/shared/data-table";
import { MetricCard } from "@/components/shared/metric-card";
import { Page, Panel } from "@/components/shared/page";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

import { useOrders, useOrderSummary } from "./api";
import { OrderCard } from "./order-card";
import { orderColumns } from "./order-columns";

const LiveOrderPanel = lazy(() => import("@/features/tracking/live-order-panel"));

export function Component() {
    const navigate = useNavigate();
    const summary = useOrderSummary();
    const active = useOrders({ page: 1, page_size: 3, group: "active" });
    const recent = useOrders({ page: 1, page_size: 6 });
    const counts = summary.data?.by_status;
    const loading = summary.isPending;
    const onTheWay = active.data?.results.find((order) => order.delivery.assigned_rider !== null);
    const others = active.data?.results.filter((order) => order !== onTheWay) ?? [];

    return (
        <Page
            title="Overview"
            description="Your deliveries at a glance."
            actions={<Button asChild><Link to="/customer/new"><PackagePlus /> New order</Link></Button>}
        >
            {summary.isError ? <ErrorState error={summary.error} onRetry={() => summary.refetch()} className="py-6" /> : (
                <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                    <MetricCard label="Active" value={summary.data?.active} icon={Truck} tone="primary" to="/customer/active" loading={loading} hint="On the way or waiting" />
                    <MetricCard label="Delivered" value={counts?.DELIVERED} icon={CircleCheckBig} tone="success" to="/customer/history?status=DELIVERED" loading={loading} hint="Handed over" />
                    <MetricCard label="Cancelled" value={counts?.CANCELLED} icon={Ban} to="/customer/history?status=CANCELLED" loading={loading} hint="Before the pickup" />
                    <MetricCard label="All orders" value={summary.data?.total} icon={Package} to="/customer/orders" loading={loading} hint="Since you joined" />
                </div>
            )}

            <section aria-label="Active deliveries" className="space-y-3">
                <div className="flex items-center justify-between">
                    <h2 className="text-base font-semibold">Active deliveries</h2>
                    {active.data && active.data.count > 3 ? (
                        <Button variant="link" size="sm" asChild><Link to="/customer/active">All {active.data.count}</Link></Button>
                    ) : null}
                </div>
                {active.isPending ? (
                    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                        {[0, 1].map((card) => <Skeleton key={card} className="h-72 rounded-lg" />)}
                    </div>
                ) : active.isError ? (
                    <Panel><ErrorState error={active.error} onRetry={() => active.refetch()} /></Panel>
                ) : active.data.count === 0 ? (
                    <Panel>
                        <EmptyState
                            icon={Truck} title="Nothing is on the way"
                            action={<Button asChild><Link to="/customer/new"><PackagePlus /> Send a parcel</Link></Button>}
                        >
                            Place an order, and you can follow the rider here from the pickup to the door.
                        </EmptyState>
                    </Panel>
                ) : (
                    <>
                        {onTheWay ? (
                            <Suspense fallback={<Skeleton className="h-96 rounded-lg" />}><LiveOrderPanel key={onTheWay.id} order={onTheWay} /></Suspense>
                        ) : null}
                        {others.length > 0 ? (
                            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                                {others.map((order) => <OrderCard key={order.id} order={order} />)}
                            </div>
                        ) : null}
                    </>
                )}
            </section>

            <Panel title="Recent orders" actions={<Button variant="ghost" size="sm" asChild><Link to="/customer/orders">All orders</Link></Button>}>
                {recent.isError ? <ErrorState error={recent.error} onRetry={() => recent.refetch()} /> : (
                    <DataTable
                        columns={orderColumns} rows={recent.data?.results ?? []} rowKey={(order) => order.id} loading={recent.isPending}
                        onOpen={(order) => navigate(`/customer/orders/${order.id}`)} openLabel={(order) => `Open order ${order.id}`}
                        empty={<EmptyState icon={Package} title="No orders yet" className="py-8" />}
                    />
                )}
            </Panel>
        </Page>
    );
}
