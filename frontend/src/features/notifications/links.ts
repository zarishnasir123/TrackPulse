import { CircleAlert, ClipboardList, type LucideIcon, Package, Truck } from "lucide-react";

import type { Notification, NotificationCategory, Role } from "@/types/api";

export const CATEGORIES: Record<NotificationCategory, { label: string; icon: LucideIcon }> = {
    order: { label: "Orders", icon: Package },
    assignment: { label: "Offers", icon: ClipboardList },
    dispatch: { label: "Dispatch", icon: CircleAlert },
    delivery: { label: "Deliveries", icon: Truck },
};

/** Where a notification leads to. It depends on who reads it. */
export function notificationLink({ category, order_id }: Pick<Notification, "category" | "order_id">, role: Role) {
    if (role === "RIDER") {
        return category === "assignment" ? "/rider" : "/rider/delivery";
    }
    if (role === "CUSTOMER") {
        return `/customer/orders/${order_id}`;
    }
    return category === "dispatch" ? `/dispatch/jobs?order=${order_id}` : `/dispatch/orders/${order_id}`;
}
