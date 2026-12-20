import { toast } from "sonner";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Button } from "@/components/ui/button";
import type { Order } from "@/types/api";

import { cancelDelivery } from "./api";

export function CancelOrder({ order, className }: { order: Order; className?: string }) {
    return (
        <ConfirmDialog
            title={`Cancel order #${order.id}?`}
            confirmLabel="Cancel the order"
            destructive
            reason={{ label: "Reason", maxLength: 500 }}
            onConfirm={async (reason) => {
                await cancelDelivery(order.delivery.id, reason);
                toast.success(`Order #${order.id} is cancelled`);
            }}
            trigger={<Button variant="outline" className={className}>Cancel order</Button>}
        >
            {order.delivery.assigned_rider
                ? "A rider is already on the way. They are released at once. This can't be undone."
                : "The search for a rider stops at once. This can't be undone."}
        </ConfirmDialog>
    );
}
