import { format, parseISO } from "date-fns";
import { CircleCheckBig, ClipboardCheck, Percent, Timer } from "lucide-react";
import { useMemo } from "react";

import { ChartPanel } from "@/components/charts/chart-panel";
import { SegmentedBar } from "@/components/charts/segmented-bar";
import { useChartTheme } from "@/components/charts/theme";
import { MetricCard } from "@/components/shared/metric-card";
import { Page, Panel } from "@/components/shared/page";
import { PeriodPicker, usePeriod } from "@/components/shared/period-picker";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { completedOption } from "@/features/analytics/options";
import { average, formatDuration, formatPercent } from "@/utils/format";

import { useOwnPerformance } from "./api";

export function Component() {
    const [period, setPeriod] = usePeriod();
    const theme = useChartTheme();
    const own = useOwnPerformance(period);
    const numbers = own.data?.performance;
    const offers = numbers?.offers;
    const answered = offers ? offers.accepted + offers.rejected + offers.expired : 0;
    const typical = numbers ? average({ seconds: numbers.delivery_seconds, count: numbers.completed }) : null;
    const days = useMemo(() => (own.data?.days ?? []).map(({ date, completed }) => ({ label: format(parseISO(date), "d MMM"), completed })), [own.data]);
    const option = useMemo(() => completedOption(theme, days), [theme, days]);

    return (
        <Page title="Performance" description="Your own numbers. Only you and the dispatchers see them." className="max-w-4xl" actions={<PeriodPicker period={period} onChange={setPeriod} />}>
            {own.isError && !own.data ? <Panel><ErrorState error={own.error} onRetry={() => own.refetch()} /></Panel> : (
                <>
                    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                        <MetricCard label="Delivered" value={numbers?.completed} icon={CircleCheckBig} tone="success" loading={own.isPending} />
                        <MetricCard label="Average time" value={typical === null ? "–" : formatDuration(typical)} icon={Timer} loading={own.isPending} hint="Acceptance to door" />
                        <MetricCard label="Acceptance rate" value={formatPercent(offers?.accepted ?? 0, answered)} icon={Percent} loading={own.isPending} hint="Of all answered offers" />
                        <MetricCard label="Offers" value={answered} icon={ClipboardCheck} loading={own.isPending} hint="Accepted, rejected, expired" />
                    </div>
                    <ChartPanel
                        title="Deliveries per day" label={`${numbers?.completed ?? 0} deliveries in the chosen days.`} option={option}
                        empty={(numbers?.completed ?? 0) === 0} loading={own.isPending} error={null} onRetry={() => void own.refetch()} stale={own.isPlaceholderData}
                        table={{ head: ["Date", "Delivered"], rows: days.map((day) => [day.label, day.completed]) }}
                    />
                    <Panel title="Your answers to offers" bodyClassName="p-4">
                        {offers && answered > 0 ? (
                            <SegmentedBar
                                label="Answers to offers"
                                parts={[
                                    { name: "Accepted", value: offers.accepted, color: theme.teal },
                                    { name: "Rejected", value: offers.rejected, color: theme.orange },
                                    { name: "Expired without an answer", value: offers.expired, color: theme.blue },
                                ]}
                            />
                        ) : <EmptyState icon={ClipboardCheck} title="No offers in these days" className="py-6" />}
                    </Panel>
                </>
            )}
        </Page>
    );
}
