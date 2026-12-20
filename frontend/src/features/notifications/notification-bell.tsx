import { Bell, BellOff, CheckCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

import { useMarkAllRead, useNotifications, useUnreadCount } from "./api";
import { NotificationItem } from "./notification-item";

export function NotificationBell() {
    const [open, setOpen] = useState(false);
    const { data: unread = 0 } = useUnreadCount();
    const latest = useNotifications({ page: 1, page_size: 6 }, open);
    const markAll = useMarkAllRead();
    const newest = latest.data?.results.reduce((id, each) => Math.max(id, each.id), 0) ?? 0;

    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger asChild>
                <Button
                    variant="ghost" size="icon" className="relative"
                    aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
                >
                    <Bell />
                    {unread > 0 ? (
                        <span className="absolute top-1 right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] leading-none font-semibold text-white tabular-nums">
                            {unread > 99 ? "99+" : unread}
                        </span>
                    ) : null}
                </Button>
            </PopoverTrigger>
            <PopoverContent align="end" className="w-[min(24rem,calc(100vw-1.5rem))] gap-0 p-0" aria-label="Notifications">
                <div className="flex h-12 items-center justify-between border-b px-4">
                    <h2 className="font-semibold">Notifications</h2>
                    <Button
                        variant="ghost" size="sm" className="-mr-2 text-muted-foreground"
                        disabled={unread === 0 || newest === 0 || markAll.isPending} onClick={() => markAll.mutate(newest)}
                    >
                        <CheckCheck /> Mark all as read
                    </Button>
                </div>
                <div className="max-h-[60vh] divide-y overflow-y-auto">
                    {latest.isPending ? <ListSkeleton rows={3} /> : null}
                    {latest.isError ? <ErrorState error={latest.error} onRetry={() => latest.refetch()} className="py-8" /> : null}
                    {latest.data?.count === 0 ? (
                        <EmptyState icon={BellOff} title="Nothing new" className="py-8">
                            You will see here what happens to your deliveries.
                        </EmptyState>
                    ) : null}
                    {latest.data?.results.map((notification) => (
                        <NotificationItem key={notification.id} notification={notification} onOpened={() => setOpen(false)} />
                    ))}
                </div>
                <div className="border-t p-2">
                    <Button variant="ghost" size="sm" className="w-full" asChild onClick={() => setOpen(false)}>
                        <Link to="/notifications">Show all notifications</Link>
                    </Button>
                </div>
            </PopoverContent>
        </Popover>
    );
}
