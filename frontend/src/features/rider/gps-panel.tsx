import { FlaskConical, MapPin, Pause, Play, Satellite } from "lucide-react";
import type { ReactNode } from "react";

import { Notice } from "@/components/shared/notice";
import { StatusDot, ToneBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { useNow } from "@/hooks/use-now";
import { cn } from "@/lib/utils";
import { config } from "@/services/env";
import { formatDistance, formatDuration } from "@/utils/format";

import { pauseSimulator, setSimulatorSpeed, SPEEDS_KMH, useGps } from "./gps/gps";

/** Two missed reports in a row are worth a warning. */
const LATE_MS = 3 * config.gpsIntervalMs;

/** Whether customers and dispatchers can see this rider right now. */
export function GpsStatus({ className }: { className?: string }) {
    const { source, starting, sentAt, fix } = useGps();
    const now = useNow();
    if (!source) {
        return (
            <p className={cn("flex items-center gap-2 text-muted-foreground", className)} role="status">
                <StatusDot tone="neutral" /> {starting ? "Looking for your position" : "GPS is off"}
            </p>
        );
    }
    const late = sentAt === null || now - sentAt > LATE_MS;
    return (
        <p className={cn("flex items-center gap-2", className)} role="status">
            <StatusDot tone={late ? "warning" : "success"} pulse={!late} />
            <span>
                {late ? "Position not received" : "Position is live"}
                <span className="text-muted-foreground">
                    {sentAt ? ` · sent ${formatDuration(Math.max(0, (now - sentAt) / 1000))} ago` : null}
                    {fix && source === "phone" ? ` · ±${Math.round(fix.accuracy)} m` : null}
                </span>
            </span>
        </p>
    );
}

export function GpsProblemNotice({ action }: { action?: ReactNode }) {
    const problem = useGps((state) => state.problem);
    const denied = useGps((state) => state.denied);
    return problem ? (
        <Notice tone={denied ? "danger" : "warning"} title={denied ? "Location is blocked" : undefined} action={action}>{problem}</Notice>
    ) : null;
}

/** Which kind of GPS is running. A simulated position must never look like a real one. */
export function SourceBadge() {
    const source = useGps((state) => state.source);
    if (!source) {
        return null;
    }
    return source === "simulator"
        ? <ToneBadge tone="warning" icon={FlaskConical}>Simulated GPS</ToneBadge>
        : <ToneBadge tone="success" icon={Satellite}>Real GPS</ToneBadge>;
}

/** Controls of the demo vehicle. They exist only in demo mode and only while it is running. */
export function SimulatorControls({ className, onMove }: {
    className?: string;
    /** Put the vehicle somewhere else. Only offered while it has nothing to drive. */
    onMove?: () => void;
}) {
    const { source, paused, speedKmh, remainingKm, roadProblem } = useGps();
    if (source !== "simulator") {
        return null;
    }
    const arrived = remainingKm === 0;
    return (
        <div className={cn("rounded-md border border-dashed border-warning/50 bg-warning-soft/40 p-3", className)}>
            <div className="flex items-center justify-between gap-3">
                <p className="text-xs text-muted-foreground">
                    <span className="block font-medium text-foreground">Simulated vehicle</span>
                    {paused ? "Standing still" : roadProblem ? <span className="text-danger">{roadProblem}</span>
                        : remainingKm === null ? "Waits for the next way"
                            : arrived ? "Has arrived" : `${formatDistance(remainingKm)} to go`}
                </p>
                <div className="flex shrink-0 gap-1.5">
                    {onMove ? <Button variant="outline" size="sm" onClick={onMove}><MapPin /> Move</Button> : null}
                    <Button variant="outline" size="sm" onClick={() => pauseSimulator(!paused)}>
                        {paused ? <Play /> : <Pause />} {paused ? "Drive on" : "Pause"}
                    </Button>
                </div>
            </div>
            <div className="mt-2.5 grid grid-cols-3 gap-1.5" role="group" aria-label="Speed">
                {SPEEDS_KMH.map((speed) => (
                    <Button
                        key={speed} variant="outline" size="sm" aria-pressed={speed === speedKmh} onClick={() => setSimulatorSpeed(speed)}
                        className={cn(speed === speedKmh && "border-primary bg-accent text-accent-foreground dark:border-primary dark:bg-accent")}
                    >
                        {speed} km/h
                    </Button>
                ))}
            </div>
        </div>
    );
}
