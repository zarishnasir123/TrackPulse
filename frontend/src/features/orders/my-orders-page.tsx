import { Package, PackagePlus } from "lucide-react";
import { Link } from "react-router";

import { EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { DELIVERY_STATUSES } from "@/features/delivery/status";

import { orderColumns } from "./order-columns";
import { OrdersList } from "./orders-list";

export function Component() {
    const create = <Button asChild><Link to="/customer/new"><PackagePlus /> New order</Link></Button>;
    return (
        <OrdersList
            title="My orders" description="Everything you have ever sent, newest first." actions={create}
            columns={orderColumns} statuses={DELIVERY_STATUSES}
            empty={<EmptyState icon={Package} title="No orders yet" action={create}>Your first order appears here as soon as it is placed.</EmptyState>}
        />
    );
}
