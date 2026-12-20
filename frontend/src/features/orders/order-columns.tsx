import { createColumnHelper } from "@tanstack/react-table";

import { DeliveryBadge } from "@/components/shared/status-badge";
import type { Order } from "@/types/api";
import { formatDuration, formatMoment } from "@/utils/format";

const column = createColumnHelper<Order>();

const number = column.accessor("id", {
    header: "Order", cell: ({ getValue }) => <span className="font-medium tabular-nums">#{getValue()}</span>,
});
const status = column.accessor("delivery.status", {
    id: "status", header: "Status", cell: ({ getValue }) => <DeliveryBadge status={getValue()} />,
});
const route = column.display({
    id: "route", header: "Route",
    cell: ({ row: { original } }) => (
        <div className="max-w-xs min-w-48 lg:max-w-md">
            <p className="truncate" title={original.dropoff_address}>{original.dropoff_address}</p>
            <p className="truncate text-xs text-muted-foreground" title={original.pickup_address}>from {original.pickup_address}</p>
        </div>
    ),
});
const rider = column.accessor((order) => order.delivery.assigned_rider?.name, {
    id: "rider", header: "Rider", cell: ({ getValue }) => getValue() ?? <span className="text-muted-foreground">–</span>,
    meta: { className: "hidden md:table-cell" },
});
const placed = column.accessor("created_at", {
    header: "Placed", cell: ({ getValue }) => <time dateTime={getValue()} className="whitespace-nowrap">{formatMoment(getValue())}</time>,
});

const finishedAt = ({ delivery }: Order) => delivery.delivered_at ?? delivery.cancelled_at ?? delivery.returned_at;

export const orderColumns = [number, status, route, rider, placed];

export const historyColumns = [
    number, status, route, rider,
    column.accessor(finishedAt, {
        id: "finished", header: "Finished",
        cell: ({ getValue }) => {
            const value = getValue();
            return value ? <time dateTime={value} className="whitespace-nowrap">{formatMoment(value)}</time> : "–";
        },
    }),
    column.display({
        id: "took", header: "Order to door", meta: { className: "hidden text-right lg:table-cell" },
        cell: ({ row: { original: { created_at, delivery } } }) => delivery.delivered_at
            ? formatDuration((Date.parse(delivery.delivered_at) - Date.parse(created_at)) / 1000)
            : <span className="text-muted-foreground">–</span>,
    }),
];
