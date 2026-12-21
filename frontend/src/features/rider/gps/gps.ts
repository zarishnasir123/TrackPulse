import { create } from "zustand";

import { queryClient } from "@/app/query-client";
import { onSignedOut } from "@/features/auth/session";
import { type LngLat, MeasuredRoute } from "@/features/map/geometry";
import { fetchRoute } from "@/features/routing/api";
import { errorText, http, toApiError } from "@/services/api-client";
import { config } from "@/services/env";
import { toServerTime } from "@/services/server-clock";
import type { GpsReading } from "@/types/api";

import { type Fix, type GpsDevice, GpsProblem, PhoneGps, SimulatedGps } from "./sources";
import { startTicker } from "./ticker";

export type GpsSource = "phone" | "simulator";

/** Where the rider has to drive. The simulator follows it, a real rider does it themselves. */
export interface DriveJob {
    /** Changes with every new way, so that each one starts only once. */
    key: string;
    target: LngLat;
}

interface GpsState {
    /** Null while no position is reported. */
    source: GpsSource | null;
    starting: boolean;
    /** Why there is no position or why it could not be sent, in words for the rider. */
    problem: string | null;
    /** The rider has refused the permission. Only the browser's settings can change that. */
    denied: boolean;
    fix: Fix | null;
    sentAt: number | null;
    /** The rest is only about the simulator. */
    roadProblem: string | null;
    paused: boolean;
    speedKmh: number;
    remainingKm: number | null;
}

export const SPEEDS_KMH = [30, 60, 120];
const SOURCE_KEY = "trackpulse-gps-source";
const ROAD_RETRY_MS = 10_000;

const OFF: GpsState = {
    source: null, starting: false, problem: null, denied: false, fix: null, sentAt: null, roadProblem: null, paused: false, speedKmh: 60,
    remainingKm: null,
};

/**
 * Reports the rider's position every few seconds while it is switched on.
 *
 * It lives outside of React, so changing the page never interrupts it. Every reading goes through
 * the same API as a phone's, also those of the simulator. What customers see comes back from the server.
 */
export const useGps = create<GpsState>(() => OFF);

let device: GpsDevice | null = null;
let stopTicker: (() => void) | null = null;
let sending = false;
let job: DriveJob | null = null;
let drivenJob: string | null = null;
let roadRetryAt = 0;

function toReading({ lat, lng, accuracy, at }: Fix): GpsReading {
    return {
        latitude: lat.toFixed(6), longitude: lng.toFixed(6), accuracy_meters: Math.round(accuracy * 10) / 10,
        recorded_at: toServerTime(at).toISOString(),
    };
}

/** Read the position and send it. One request at a time: a slow network must not pile them up. */
async function report() {
    if (!device || sending) {
        return;
    }
    const current = device;
    sending = true;
    try {
        void followJob();
        const fix = await current.read();
        if (device !== current) {
            return;
        }
        useGps.setState({ fix, denied: false, remainingKm: current instanceof SimulatedGps ? current.remainingKm : null });
        await http.post("/api/riders/me/location/", toReading(fix), { timeout: 8000 });
        if (device === current) {
            useGps.setState({ sentAt: Date.now(), problem: null });
        }
    } catch (error) {
        if (device !== current) {
            return;
        }
        if (error instanceof GpsProblem) {
            useGps.setState({ problem: error.message, denied: error.denied });
        } else if (toApiError(error).code !== "stale_location") {
            // The next reading follows in a moment. A newer position is worth more than a repeated old one.
            const reason = toApiError(error).isTemporary ? "The app keeps trying." : errorText(error);
            useGps.setState({ problem: `Your position could not be sent. ${reason}` });
        }
    } finally {
        sending = false;
    }
}

/** Let the simulator drive to the current target. Real roads only: without a route it stays where it is. */
async function followJob() {
    if (!(device instanceof SimulatedGps) || (job?.key ?? null) === drivenJob || Date.now() < roadRetryAt) {
        return;
    }
    const simulator = device;
    const wanted = job;
    drivenJob = wanted?.key ?? null;
    simulator.park();
    if (!wanted) {
        return;
    }
    try {
        const route = await fetchRoute(simulator.position, wanted.target, AbortSignal.timeout(45_000));
        if (device === simulator && job?.key === wanted.key) {
            simulator.drive(new MeasuredRoute(route.points));
            useGps.setState({ roadProblem: null });
        }
    } catch (error) {
        if (device === simulator && job?.key === wanted.key) {
            drivenJob = null;
            roadRetryAt = Date.now() + ROAD_RETRY_MS;
            useGps.setState({ roadProblem: `There is no road to drive on. ${errorText(error)}` });
        }
    }
}

/** Say where the rider has to go next, or null when they can stay where they are. */
export function setDriveJob(next: DriveJob | null) {
    job = next;
}

/** Start reporting. It fails with a GpsProblem if the device has no position. */
export async function startGps(source: GpsSource, from: LngLat | null) {
    stopGps();
    useGps.setState({ ...OFF, starting: true, speedKmh: useGps.getState().speedKmh });
    try {
        const [lng, lat] = config.mapCenter;
        device = source === "simulator" ? new SimulatedGps(from ?? { lng, lat }, useGps.getState().speedKmh) : new PhoneGps();
        const started = device;
        const fix = await device.read();
        if (device !== started) {
            return;
        }
        useGps.setState({ source, starting: false, fix });
        sessionStorage.setItem(SOURCE_KEY, source);
        stopTicker = startTicker(config.gpsIntervalMs, () => void report());
        await report();
    } catch (error) {
        const problem = error instanceof GpsProblem ? error : new GpsProblem("This device can't find its position right now.");
        stopGps();
        useGps.setState({ problem: problem.message, denied: problem.denied });
        throw problem;
    }
}

export function stopGps() {
    stopTicker?.();
    stopTicker = null;
    device?.stop();
    device = null;
    drivenJob = null;
    roadRetryAt = 0;
    sessionStorage.removeItem(SOURCE_KEY);
    useGps.setState({ ...OFF, speedKmh: useGps.getState().speedKmh });
}

/** After a reload: go on as before. A phone is only asked if that opens no question to the rider. */
export async function resumeGps(from: LngLat | null) {
    const source = sessionStorage.getItem(SOURCE_KEY);
    if (device || useGps.getState().starting) {
        return;
    }
    if (source === "simulator" && config.demoMode) {
        await startGps("simulator", from);
    } else if (source === "phone") {
        const permission = await navigator.permissions?.query({ name: "geolocation" }).catch(() => null);
        if (permission?.state === "granted" && !device) {
            await startGps("phone", null);
        }
    }
}

/**
 * Put the simulated vehicle somewhere else and report it at once. Only while it has no way to
 * drive: a delivery is driven on the road, never skipped.
 */
export function placeSimulator(point: LngLat) {
    if (!(device instanceof SimulatedGps) || job) {
        return false;
    }
    device.placeAt(point);
    useGps.setState({ fix: { ...point, accuracy: 5, at: Date.now() }, remainingKm: null });
    void report();
    return true;
}

export function pauseSimulator(paused: boolean) {
    if (device instanceof SimulatedGps) {
        device.paused = paused;
        useGps.setState({ paused });
    }
}

export function setSimulatorSpeed(speedKmh: number) {
    if (device instanceof SimulatedGps) {
        device.speedKmh = speedKmh;
    }
    useGps.setState({ speedKmh });
}

/** A fresh reading as proof for "I have arrived". Without GPS the server uses the last one it knows. */
export async function takeReading(): Promise<Partial<GpsReading>> {
    if (!device) {
        return {};
    }
    return toReading(await device.read());
}

onSignedOut(() => {
    stopGps();
    setDriveJob(null);
    queryClient.removeQueries({ queryKey: ["rider"] });
});
