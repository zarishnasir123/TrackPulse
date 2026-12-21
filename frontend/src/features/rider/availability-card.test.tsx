import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { queryClient } from "@/app/query-client";
import type { LngLat } from "@/features/map/geometry";
import { setAccessToken } from "@/services/api-client";
import { config } from "@/services/env";
import { fakeServer, tokenFor } from "@/test/fake-server";
import type { Rider } from "@/types/api";

import { AvailabilityCard } from "./availability-card";
import { stopGps } from "./gps/gps";

const SHOP = { lng: 74.20575, lat: 32.14597 };
const POSITION = "POST /api/riders/me/location/";
const ONLINE = "POST /api/riders/me/go-online/";

vi.mock("./vehicle-place-map", () => ({
    default: ({ onPick }: { onPick: (point: LngLat) => void }) => <button type="button" onClick={() => onPick(SHOP)}>Click on the map</button>,
}));

const rider = {
    id: 3, is_online: false, availability_status: "AVAILABLE", vehicle_type: "MOTORCYCLE",
    latest_location: { latitude: "32.330000", longitude: "74.350000", recorded_at: new Date().toISOString() },
} as unknown as Rider;

beforeEach(() => {
    setAccessToken(tokenFor(3));
    config.demoMode = true;
});
afterEach(() => stopGps());

test("the simulated vehicle starts where the rider has put it, and only then the rider is online", async () => {
    const server = fakeServer({ [POSITION]: () => ({ status: 202, data: {} }), [ONLINE]: () => ({ status: 200, data: { rider: { ...rider, is_online: true } } }) });
    render(<QueryClientProvider client={queryClient}><AvailabilityCard rider={rider} /></QueryClientProvider>);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Go online with simulated GPS" }));
    expect(await screen.findByRole("dialog", { name: "Where does the simulated vehicle stand?" })).toBeInTheDocument();
    expect(server.count(POSITION)).toBe(0);

    await user.click(await screen.findByRole("button", { name: "Click on the map" }));
    await user.click(screen.getByRole("button", { name: "Start here" }));
    await waitFor(() => expect(server.count(ONLINE)).toBe(1));
    expect(JSON.parse(server.last(POSITION)!.data as string)).toMatchObject({ latitude: "32.145970", longitude: "74.205750" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("real GPS needs no place, and the dialog can be left without a change", async () => {
    const server = fakeServer({});
    render(<QueryClientProvider client={queryClient}><AvailabilityCard rider={rider} /></QueryClientProvider>);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Go online with simulated GPS" }));
    await user.click(await screen.findByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(server.count(POSITION) + server.count(ONLINE)).toBe(0);
    expect(screen.getByRole("button", { name: "Go online" })).toBeInTheDocument();
});
