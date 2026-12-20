import { BellOff, CheckCheck } from "lucide-react";
import { useSearchParams } from "react-router";

import { FilterSelect } from "@/components/shared/filter-select";
import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { Segmented } from "@/components/shared/segmented";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import type { NotificationCategory } from "@/types/api";

import { useMarkAllRead, useNotifications, useUnreadCount } from "./api";
import { CATEGORIES } from "./links";
import { NotificationItem } from "./notification-item";

const PAGE_SIZE = 20;

export function Component() {
    const [params, setParams] = useSearchParams();
    const page = Math.max(1, Number(params.get("page")) || 1);
    const unreadOnly = params.get("show") === "unread";
    const category = (params.get("category") ?? "") as NotificationCategory | "";
    const { data: unread = 0 } = useUnreadCount();
    const markAll = useMarkAllRead();
    const list = useNotifications({
        page, page_size: PAGE_SIZE, unread: unreadOnly || undefined, category: category || undefined,
    });
    const newest = list.data?.results.reduce((id, each) => Math.max(id, each.id), 0) ?? 0;

    const change = (name: string, value: string) => setParams((current) => {
        const next = new URLSearchParams(current);
        if (value) {
            next.set(name, value);
        } else {
            next.delete(name);
        }
        if (name !== "page") {
            next.delete("page");
        }
        return next;
    }, { replace: name !== "page" });

    return (
        <Page
            title="Notifications"
            description={unread ? `${unread} unread` : "Everything is read"}
            actions={(
                <Button variant="outline" size="sm" disabled={unread === 0 || newest === 0 || markAll.isPending} onClick={() => markAll.mutate(newest)}>
                    <CheckCheck /> Mark all as read
                </Button>
            )}
        >
            <Panel
                className="mx-auto max-w-3xl"
                toolbar={(
                    <Segmented
                        label="Show" value={unreadOnly ? "unread" : "all"} onChange={(value) => change("show", value === "unread" ? value : "")}
                        options={[{ value: "all", label: "All" }, { value: "unread", label: "Unread" }]}
                    />
                )}
                actions={(
                    <FilterSelect
                        label="Category" anyLabel="All categories" value={category} onChange={(value) => change("category", value)}
                        options={(Object.keys(CATEGORIES) as NotificationCategory[]).map((value) => ({ value, label: CATEGORIES[value].label }))}
                    />
                )}
            >
                {list.isPending ? <ListSkeleton /> : null}
                {list.isError ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : null}
                {list.data?.results.length === 0 ? (
                    <EmptyState icon={BellOff} title={unreadOnly ? "No unread notifications" : "No notifications yet"} />
                ) : null}
                <div className="divide-y">
                    {list.data?.results.map((notification) => <NotificationItem key={notification.id} notification={notification} />)}
                </div>
                {list.data && list.data.count > PAGE_SIZE ? (
                    <Pagination page={page} pageSize={PAGE_SIZE} count={list.data.count} onPage={(next) => change("page", String(next))} noun="notifications" />
                ) : null}
            </Panel>
        </Page>
    );
}
