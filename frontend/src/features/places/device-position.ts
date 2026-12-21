import type { DevicePosition } from "@/features/map/my-location";
import { config } from "@/services/env";

type Problem = "insecure" | "unsupported" | "denied" | "unavailable" | "timeout";

const MESSAGES: Record<Problem, string> = {
    insecure: "Browsers share a location only with secure (HTTPS) pages.",
    unsupported: "This browser can't find your location.",
    denied: "Your browser blocks the location for this page. You can allow it in the settings of the browser.",
    unavailable: "Your device can't find its location right now.",
    timeout: "Finding your location took too long.",
};

export class DevicePositionError extends Error {
    constructor(readonly problem: Problem) {
        super(MESSAGES[problem]);
    }
}

/** Only for browsers that can't tell whether the permission was refused. */
let refused = false;

async function isRefused() {
    try {
        return (await navigator.permissions.query({ name: "geolocation" })).state === "denied";
    } catch {
        return refused;
    }
}

/**
 * Read the position of this device once, because the user has just asked for it.
 *
 * Customers are never followed. The position stays in the order form and is not reported anywhere,
 * unlike the positions of riders, which go through Kafka and Redis.
 */
export async function readDevicePosition(): Promise<DevicePosition> {
    if (!window.isSecureContext) {
        throw new DevicePositionError("insecure");
    }
    if (!("geolocation" in navigator)) {
        throw new DevicePositionError("unsupported");
    }
    // Somebody who said no is not asked again and again. They get the other two ways instead.
    if (await isRefused()) {
        throw new DevicePositionError("denied");
    }
    return new Promise((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(
            ({ coords }) => resolve({ lng: coords.longitude, lat: coords.latitude, accuracy: Math.max(1, coords.accuracy) }),
            (error) => {
                refused = error.code === error.PERMISSION_DENIED;
                reject(new DevicePositionError(refused ? "denied" : error.code === error.TIMEOUT ? "timeout" : "unavailable"));
            },
            { enableHighAccuracy: true, timeout: config.locationTimeoutMs, maximumAge: 0 },
        );
    });
}
