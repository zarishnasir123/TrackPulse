import { useNavigate } from "react-router";

import { useSession } from "@/features/auth/session";
import { cn } from "@/lib/utils";
import type { Notification } from "@/types/api";
import { formatAgo, formatFullDate } from "@/utils/format";

import { useMarkRead } from "./api";
import { CATEGORIES, notificationLink } from "./links";

export function NotificationItem({ notification, onOpened }: { notification: Notification; onOpened?: () => void }) {
    const navigate = useNavigate();
    const role = useSession((state) => state.user!.role);
    const markRead = useMarkRead();
    const { icon: Icon } = CATEGORIES[notification.category];
    const unread = notification.read_at === null;

    const open = () => {
        if (unread) {
            markRead.mutate(notification.id);
        }
        onOpened?.();
        void navigate(notificationLink(notification, role));
    };

    return (
        <button
            type="button"
            onClick={open}
            className="flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-muted/60 focus-visible:bg-muted focus-visible:outline-none"
        >
            <span className={cn(
                "mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md",
                unread ? "bg-accent text-accent-foreground" : "bg-muted text-muted-foreground",
            )}>
                <Icon className="size-4" aria-hidden="true" />
            </span>
            <span className="min-w-0 flex-1">
                <span className="flex items-baseline justify-between gap-3">
                    <span className={cn("truncate", unread ? "font-semibold" : "font-medium text-muted-foreground")}>
                        {notification.title}
                    </span>
                    <time
                        className="shrink-0 text-xs text-muted-foreground"
                        dateTime={notification.occurred_at} title={formatFullDate(notification.occurred_at)}
                    >
                        {formatAgo(notification.occurred_at)}
                    </time>
                </span>
                <span className="mt-0.5 block text-muted-foreground">{notification.message}</span>
            </span>
            {unread ? (
                <span className="mt-2 size-2 shrink-0 rounded-full bg-primary"><span className="sr-only">Unread</span></span>
            ) : null}
        </button>
    );
}
