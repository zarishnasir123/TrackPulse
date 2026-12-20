import { LoaderCircle, Power } from "lucide-react";
import { useState } from "react";

import { Notice } from "@/components/shared/notice";
import { Button } from "@/components/ui/button";
import { AVAILABILITY } from "@/features/delivery/status";
import { toLngLat } from "@/features/map/geometry";
import { cn } from "@/lib/utils";
import { errorText } from "@/services/api-client";
import type { Rider } from "@/types/api";

import { setOnline } from "./api";
import { GoOnlineButtons } from "./go-online-buttons";
import { type GpsSource, startGps, stopGps, useGps } from "./gps/gps";
import { GpsProblem } from "./gps/sources";
import { GpsProblemNotice, GpsStatus, SimulatorControls, SourceBadge } from "./gps-panel";

const DETAILS = {
    OFFLINE: "Go online to get delivery offers. Your position is reported only while you are online.",
    AVAILABLE: "You get an offer as soon as you are the nearest free rider.",
    RESERVED: "An offer is waiting for your answer.",
    BUSY: "You get no new offers until this delivery is finished.",
};

/** The main switch of a working day: online needs a position, offline stops reporting it. */
export function AvailabilityCard({ rider }: { rider: Rider }) {
    const source = useGps((state) => state.source);
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const state = rider.is_online ? rider.availability_status : "OFFLINE";
    const last = rider.latest_location;

    const run = async (change: () => Promise<unknown>) => {
        setBusy(true);
        setProblem(null);
        try {
            await change();
        } catch (error) {
            // GPS problems have their own message below.
            setProblem(error instanceof GpsProblem ? null : errorText(error));
        } finally {
            setBusy(false);
        }
    };
    const start = (kind: GpsSource) => void run(async () => {
        await startGps(kind, last && toLngLat(last.latitude, last.longitude));
        if (!rider.is_online) {
            await setOnline(true);
        }
    });
    const goOffline = () => void run(async () => {
        await setOnline(false);
        stopGps();
    });

    return (
        <section className="rounded-lg border bg-card shadow-xs" aria-label="Availability">
            <div className="flex items-start gap-4 p-4">
                <span className={cn(
                    "flex size-11 shrink-0 items-center justify-center rounded-full",
                    state === "OFFLINE" ? "bg-muted text-muted-foreground" : "bg-success-soft text-success",
                )}>
                    {busy ? <LoaderCircle className="size-5 animate-spin" /> : <Power className="size-5" aria-hidden="true" />}
                </span>
                <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <h2 className="text-lg leading-6 font-semibold">
                            {state === "OFFLINE" ? "You are offline" : state === "AVAILABLE" ? "You are online" : `You are ${AVAILABILITY[state].label.toLowerCase()}`}
                        </h2>
                        <SourceBadge />
                    </div>
                    <p className="mt-0.5 text-muted-foreground">{DETAILS[state]}</p>
                </div>
            </div>
            <div className="space-y-3 border-t p-4">
                {problem ? <Notice tone="danger">{problem}</Notice> : null}
                <GpsProblemNotice />
                {rider.is_online ? (
                    <>
                        <div className="flex flex-wrap items-center justify-between gap-3">
                            <GpsStatus />
                            {state === "AVAILABLE" ? <Button variant="outline" disabled={busy} onClick={goOffline}><Power /> Go offline</Button> : null}
                        </div>
                        {source ? <SimulatorControls /> : (
                            <div className="space-y-3">
                                <Notice tone="warning" title="Nobody can see you">You are online, but this device does not report a position.</Notice>
                                <GoOnlineButtons online busy={busy} onStart={start} />
                            </div>
                        )}
                    </>
                ) : <GoOnlineButtons busy={busy} onStart={start} />}
            </div>
        </section>
    );
}
