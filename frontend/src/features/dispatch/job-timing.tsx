import { useNow } from "@/hooks/use-now";
import type { DispatchJob } from "@/types/api";
import { formatDuration, formatMoment } from "@/utils/format";

/** What a job is waiting for, in words. */
export function JobTiming({ job }: { job: DispatchJob }) {
    const now = useNow();
    const until = (moment: string) => Math.max(0, (Date.parse(moment) - now) / 1000);
    if (job.status === "RETRY_SCHEDULED" && job.next_retry_at) {
        const left = until(job.next_retry_at);
        return <>{left > 0 ? `Next search in ${formatDuration(left)}` : "Next search is due"}</>;
    }
    if (job.status === "ESCALATED") {
        return <>Search ended {formatMoment(job.updated_at)}</>;
    }
    if (job.status === "ASSIGNED" || job.status === "CANCELLED") {
        return <>{formatMoment(job.updated_at)}</>;
    }
    const left = until(job.deadline_at);
    return <>{left > 0 ? `${formatDuration(left)} until escalation` : "Deadline reached"}</>;
}
