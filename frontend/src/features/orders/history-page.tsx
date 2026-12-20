import { History } from "lucide-react";

import { EmptyState } from "@/components/shared/states";

import { historyColumns } from "./order-columns";
import { OrdersList } from "./orders-list";

export function Component() {
    return (
        <OrdersList
            title="Delivery history" description="Delivered, cancelled and returned orders." group="finished"
            columns={historyColumns} statuses={["DELIVERED", "CANCELLED", "RETURNED"]}
            empty={<EmptyState icon={History} title="Nothing is finished yet">Orders move here once they are delivered, cancelled or returned.</EmptyState>}
        />
    );
}
