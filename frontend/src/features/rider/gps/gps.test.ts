import { signOut, useSession } from "@/features/auth/session";
import { setAccessToken } from "@/services/api-client";
import { config } from "@/services/env";
import { fakeServer, refused, tokenFor } from "@/test/fake-server";

import { pauseSimulator, placeSimulator, resumeGps, setDriveJob, setSimulatorSpeed, startGps, stopGps, useGps } from "./gps";

const POSITION = "POST /api/riders/me/location/";
const ROUTE = "POST /api/routes/preview/";
const home = { lng: 74.19, lat: 32.17 };
const target = { lng: 74.2, lat: 32.17 };
const accepted = { status: 202, data: {} };
/** A straight street of about 940 metres. */
const road = { status: 200, data: { distance_km: 0.94, estimated_duration_seconds: 90, route_geometry: { type: "LineString", coordinates: [[74.19, 32.17], [74.2, 32.17]] } } };

const tick = () => vi.advanceTimersByTimeAsync(config.gpsIntervalMs);
const longitude = () => useGps.getState().fix!.lng;

beforeEach(() => {
    vi.useFakeTimers();
    setAccessToken(tokenFor(5));
    config.demoMode = true;
});
afterEach(() => {
    stopGps();
    setDriveJob(null);
    vi.useRealTimers();
});

test("the simulator drives along the road to the target and stops there", async () => {
    const server = fakeServer({ [POSITION]: () => accepted, [ROUTE]: () => road });
    await startGps("simulator", home);
    setSimulatorSpeed(120);
    setDriveJob({ key: "1-IN_TRANSIT", target });
    await tick();
    await tick();
    // 120 km/h are 100 metres in three seconds.
    expect(longitude()).toBeGreaterThan(74.1908);
    expect(longitude()).toBeLessThan(74.1925);

    pauseSimulator(true);
    await tick();
    const here = longitude();
    await tick();
    expect(longitude()).toBe(here);
    // A standing vehicle still has a current position.
    const sent = server.count(POSITION);
    await tick();
    expect(server.count(POSITION)).toBe(sent + 1);

    pauseSimulator(false);
    for (let round = 0; round < 12; round += 1) {
        await tick();
    }
    expect(useGps.getState()).toMatchObject({ fix: target, remainingKm: 0, problem: null });
    expect(server.count(ROUTE)).toBe(1);
});

test("a waiting simulated vehicle can be put somewhere else, but a delivery is never skipped", async () => {
    const server = fakeServer({ [POSITION]: () => accepted, [ROUTE]: () => road });
    await startGps("simulator", home);
    const elsewhere = { lng: 74.21, lat: 32.15 };
    expect(placeSimulator(elsewhere)).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    // Reported at once, not only with the next tick.
    expect(JSON.parse(server.last(POSITION)!.data as string)).toMatchObject({ latitude: "32.150000", longitude: "74.210000" });
    await tick();
    expect(useGps.getState().fix).toMatchObject(elsewhere);

    setDriveJob({ key: "1-EN_ROUTE_TO_PICKUP", target });
    expect(placeSimulator(home)).toBe(false);
    await tick();
    expect(longitude()).toBeGreaterThan(elsewhere.lng - 0.01);
    expect(useGps.getState().fix).not.toMatchObject(home);
});

test("without a road the simulator stays where it is and tries again", async () => {
    let roads = false;
    fakeServer({ [POSITION]: () => accepted, [ROUTE]: () => (roads ? road : refused(503, "road_graph_unavailable")) });
    await startGps("simulator", home);
    setDriveJob({ key: "1-IN_TRANSIT", target });
    await tick();
    await tick();
    expect(longitude()).toBe(home.lng);
    expect(useGps.getState().roadProblem).toContain("no road");
    roads = true;
    await vi.advanceTimersByTimeAsync(20_000);
    expect(longitude()).toBeGreaterThan(home.lng);
    expect(useGps.getState().roadProblem).toBeNull();
});

test("a slow server gets one position at a time, and a failure does not stop the reports", async () => {
    let answer: (value: typeof accepted) => void = () => {};
    let down = false;
    const server = fakeServer({ [POSITION]: () => (down ? refused(503, "location_not_accepted") : new Promise((resolve) => { answer = resolve; })) });
    const started = startGps("simulator", home);
    await vi.advanceTimersByTimeAsync(0);
    await tick();
    await tick();
    expect(server.count(POSITION)).toBe(1);
    answer(accepted);
    await started;
    down = true;
    await tick();
    expect(useGps.getState().problem).toContain("could not be sent");
    down = false;
    await tick();
    answer(accepted);
    await vi.advanceTimersByTimeAsync(0);
    expect(useGps.getState().problem).toBeNull();
});

test("signing out stops the reports at once", async () => {
    const server = fakeServer({ [POSITION]: () => accepted, "POST /api/auth/logout/": () => ({ status: 204 }) });
    useSession.setState({ status: "signed-in", user: { id: 5, username: "rider", email: "r@example.test", role: "RIDER" } });
    await startGps("simulator", home);
    await signOut();
    const sent = server.count(POSITION);
    await tick();
    await tick();
    expect(server.count(POSITION)).toBe(sent);
    expect(useGps.getState().source).toBeNull();
    expect(sessionStorage.getItem("trackpulse-gps-source")).toBeNull();
});

describe("with the GPS of the phone", () => {
    const geolocation = { watchPosition: vi.fn(() => 1), clearWatch: vi.fn(), getCurrentPosition: vi.fn() };
    beforeEach(() => Object.defineProperty(navigator, "geolocation", { value: geolocation, configurable: true }));

    test("a refused permission leaves it off and says what to do", async () => {
        const server = fakeServer({ [POSITION]: () => accepted });
        geolocation.getCurrentPosition.mockImplementation((_ok, fail) => fail({ code: 1, PERMISSION_DENIED: 1, TIMEOUT: 3 }));
        await expect(startGps("phone", null)).rejects.toThrow("Allow it in the browser's settings");
        expect(useGps.getState()).toMatchObject({ source: null, denied: true });
        await tick();
        expect(server.count(POSITION)).toBe(0);
    });

    test("a phone that stands still stays visible, and one that moves is followed", async () => {
        const server = fakeServer({ [POSITION]: () => accepted });
        const standing = { coords: { longitude: 74.1, latitude: 32.1, accuracy: 9 }, timestamp: Date.now() - 60_000 };
        geolocation.getCurrentPosition.mockImplementation((ok) => ok(standing));
        await startGps("phone", null);
        await tick();
        await tick();
        expect(server.count(POSITION)).toBe(3);
        const { recorded_at } = JSON.parse(server.last(POSITION)!.data as string) as { recorded_at: string };
        expect(Date.now() - Date.parse(recorded_at)).toBeLessThan(5000);

        const [moved] = geolocation.watchPosition.mock.lastCall as unknown as [(position: object) => void];
        vi.advanceTimersByTime(2000);
        moved({ coords: { longitude: 74.2, latitude: 32.1, accuracy: 9 }, timestamp: Date.now() });
        await vi.advanceTimersByTimeAsync(1000);
        expect(longitude()).toBe(74.2);
    });

    test("after a reload it only continues if that opens no question", async () => {
        fakeServer({ [POSITION]: () => accepted });
        geolocation.getCurrentPosition.mockImplementation((ok) => ok({ coords: { longitude: 74.1, latitude: 32.1, accuracy: 9 }, timestamp: Date.now() }));
        const permission = { state: "prompt" };
        Object.defineProperty(navigator, "permissions", { value: { query: async () => permission }, configurable: true });
        sessionStorage.setItem("trackpulse-gps-source", "phone");
        await resumeGps(home);
        expect(useGps.getState().source).toBeNull();
        permission.state = "granted";
        await resumeGps(home);
        expect(useGps.getState()).toMatchObject({ source: "phone", fix: { lng: 74.1, lat: 32.1 } });
    });
});

test("outside of demo mode a reload never brings the simulator back", async () => {
    config.demoMode = false;
    sessionStorage.setItem("trackpulse-gps-source", "simulator");
    await resumeGps(home);
    expect(useGps.getState().source).toBeNull();
});
