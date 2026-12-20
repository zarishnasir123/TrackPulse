import { useNavigate } from "react-router";
import { toast } from "sonner";

import { queryClient } from "@/app/query-client";
import { useSession } from "@/features/auth/session";
import { useLiveChannel } from "@/hooks/use-live-channel";
import type { LiveMessage } from "@/services/live-messages";
import { keys } from "@/services/query-keys";
import type { Notification, Role } from "@/types/api";

import { notificationLink } from "./links";

const UPDATES_TICKET = "/api/live/updates/ticket/";
const REFRESH_DELAY_MS = 800;

type Topic = Extract<LiveMessage, { type: "operations.changed" }>["topic"];

const OUTDATED_BY: Record<Topic, readonly (readonly string[])[]> = {
    analytics: [keys.analytics],
    delivery: [keys.dispatchOrders, keys.activity, keys.riders, keys.exceptions, keys.overview],
    dispatch: [keys.jobs, keys.riders, keys.overview],
};

const waiting = new Set<Topic>();
let timer: ReturnType<typeof setTimeout> | undefined;

/** Load changed figures again. Several changes in a short time lead to one request each, not to many. */
function refreshSoon(topic: Topic) {
    waiting.add(topic);
    timer ??= setTimeout(() => {
        timer = undefined;
        const outdated = new Set([...waiting].flatMap((each) => OUTDATED_BY[each]));
        waiting.clear();
        outdated.forEach((queryKey) => void queryClient.invalidateQueries({ queryKey }));
    }, REFRESH_DELAY_MS);
}

const shown = new Set<number>();

/** An order that the customer has just placed is no news, and offers open a window of their own. */
function deservesToast({ category }: Pick<Notification, "category">, role: Role) {
    return role === "CUSTOMER" ? category === "delivery" : category !== "assignment";
}

/** Keeps the whole app current while somebody is signed in. Use it once, in the frame of the app. */
export function useLiveUpdates() {
    const navigate = useNavigate();
    const role = useSession((state) => state.user?.role);

    return useLiveChannel(UPDATES_TICKET, (message) => {
        if (message.type === "operations.changed") {
            refreshSoon(message.topic);
        } else if (message.type === "updates.snapshot") {
            const known = queryClient.getQueryData<number>(keys.unread);
            queryClient.setQueryData(keys.unread, message.unread_count);
            if (known !== undefined && known !== message.unread_count) {
                // Something arrived or was read while this page was not listening.
                void queryClient.invalidateQueries({ queryKey: ["notifications", "list"] });
            }
        } else if (message.type === "notification.created" && role) {
            const { notification } = message;
            // Kafka may deliver an event twice. The notification keeps its ID, so nobody sees it twice.
            if (shown.has(notification.id)) {
                return;
            }
            shown.add(notification.id);
            queryClient.setQueryData<number>(keys.unread, (count) => (count ?? 0) + 1);
            void queryClient.invalidateQueries({ queryKey: ["notifications", "list"] });
            if (role === "CUSTOMER") {
                void queryClient.invalidateQueries({ queryKey: keys.orders });
            } else if (role === "RIDER") {
                void queryClient.invalidateQueries({ queryKey: keys.rider });
            }
            if (deservesToast(notification, role)) {
                toast(notification.title, {
                    id: `notification-${notification.id}`,
                    description: notification.message,
                    action: { label: "Open", onClick: () => navigate(notificationLink(notification, role)) },
                });
            }
        }
    });
}
