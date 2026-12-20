import { StatusDot } from "@/components/shared/status-badge";
import { useOverview } from "@/features/dispatch/api";
import { useNow } from "@/hooks/use-now";
import { formatAgo, formatFullDate, plural } from "@/utils/format";

/** Says when totals are incomplete, because the Kafka consumer that counts them has not caught up. */
export function Freshness() {
    const { data } = useOverview();
    useNow(15_000);
    if (!data) {
        return null;
    }
    const { pending_events, last_processed_at } = data.pipeline;
    const behind = pending_events > 0;
    return (
        <p role="status" className="flex items-center gap-2 text-xs text-muted-foreground" title={last_processed_at ? `Last counted event: ${formatFullDate(last_processed_at)}` : undefined}>
            <StatusDot tone={behind ? "warning" : "success"} />
            {behind
                ? `${plural(pending_events, "event is", "events are")} still being counted`
                : last_processed_at ? `Totals are complete · last event ${formatAgo(last_processed_at)}` : "Totals are complete"}
        </p>
    );
}
