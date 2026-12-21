import { config } from "@/services/env";

const getCurrentPosition = vi.fn<Geolocation["getCurrentPosition"]>();
const error = (code: number) => ({ code, PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 }) as GeolocationPositionError;
const fails = (code: number) => getCurrentPosition.mockImplementation((_found, failed) => failed?.(error(code)));

/** What the browser can do and what the customer has answered before. */
function browser({ state = "prompt", secure = true, geolocation = { getCurrentPosition } as object | null } = {}) {
    Object.defineProperty(window, "isSecureContext", { value: secure, configurable: true });
    Object.defineProperty(navigator, "permissions", { value: state === "unknown" ? undefined : { query: async () => ({ state }) }, configurable: true });
    if (geolocation) {
        Object.defineProperty(navigator, "geolocation", { value: geolocation, configurable: true });
    } else {
        Reflect.deleteProperty(navigator, "geolocation");
    }
}

async function read() {
    const { readDevicePosition } = await import("./device-position");
    return readDevicePosition();
}

beforeEach(() => {
    vi.resetModules();
    getCurrentPosition.mockReset();
});

test("one reading gives the position and how exact it is", async () => {
    browser();
    getCurrentPosition.mockImplementation((found) => found({ coords: { longitude: 74.19, latitude: 32.17, accuracy: 24 } } as GeolocationPosition));
    await expect(read()).resolves.toEqual({ lng: 74.19, lat: 32.17, accuracy: 24 });
    expect(getCurrentPosition).toHaveBeenCalledTimes(1);
    // A position from the memory of the device could be from another place.
    expect(getCurrentPosition.mock.lastCall![2]).toMatchObject({ timeout: config.locationTimeoutMs, maximumAge: 0 });
});

test("somebody who has refused is not asked again", async () => {
    browser({ state: "denied" });
    await expect(read()).rejects.toMatchObject({ problem: "denied" });
    expect(getCurrentPosition).not.toHaveBeenCalled();

    // Not every browser tells the answer in advance. Then the first refusal counts.
    browser({ state: "unknown" });
    fails(1);
    await expect(read()).rejects.toThrow("Your browser blocks the location");
    await expect(read()).rejects.toMatchObject({ problem: "denied" });
    expect(getCurrentPosition).toHaveBeenCalledTimes(1);
});

test.each([[2, "unavailable"], [3, "timeout"]])("error %i of the browser means %s, and the next try is a new one", async (code, problem) => {
    browser();
    fails(code);
    await expect(read()).rejects.toMatchObject({ problem });
    await expect(read()).rejects.toMatchObject({ problem });
    expect(getCurrentPosition).toHaveBeenCalledTimes(2);
});

test("pages without HTTPS and browsers without the function say so", async () => {
    browser({ secure: false });
    await expect(read()).rejects.toThrow("HTTPS");
    browser({ geolocation: null });
    await expect(read()).rejects.toMatchObject({ problem: "unsupported" });
    expect(getCurrentPosition).not.toHaveBeenCalled();
});
