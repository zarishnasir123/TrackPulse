import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { LngLat } from "@/features/map/geometry";
import { searchPlaces } from "@/features/places/api";
import { DevicePositionError, readDevicePosition } from "@/features/places/device-position";

import { VehiclePlaceDialog } from "./vehicle-place-dialog";

const LAST = { lng: 74.19171, lat: 32.1742 };
const SHOP = { lng: 74.20575, lat: 32.14597 };
const FAR_AWAY = { lng: 73.0479, lat: 33.6844 };

vi.mock("./vehicle-place-map", () => ({
    // The real map needs WebGL. This button does what a click on it does.
    default: ({ onPick }: { onPick: (point: LngLat) => void }) => <button type="button" onClick={() => onPick(SHOP)}>Click on the map</button>,
}));
vi.mock("@/features/places/api", () => ({ canSearchPlaces: true, addressAt: vi.fn(), searchPlaces: vi.fn() }));
vi.mock("@/features/places/device-position", async (original) => ({
    ...(await original<typeof import("@/features/places/device-position")>()), readDevicePosition: vi.fn(),
}));

const onConfirm = vi.fn<(point: LngLat) => void>();

async function show(start: LngLat | null = LAST) {
    render(
        <QueryClientProvider client={new QueryClient()}>
            <VehiclePlaceDialog open onOpenChange={() => {}} start={start} confirmLabel="Start here" onConfirm={onConfirm} />
        </QueryClientProvider>,
    );
    await screen.findByRole("button", { name: "Click on the map" });
    return userEvent.setup();
}

beforeEach(() => {
    onConfirm.mockReset();
    vi.mocked(readDevicePosition).mockReset().mockResolvedValue({ ...SHOP, accuracy: 24 });
    vi.mocked(searchPlaces).mockReset();
});

test("the last known place is ready, so one click starts there", async () => {
    const user = await show();
    expect(screen.getByText("32.17420, 74.19171")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start here" }));
    expect(onConfirm).toHaveBeenCalledWith(LAST);
});

test("the own position is read once, only after the click, and a rough one is pointed out", async () => {
    vi.mocked(readDevicePosition).mockResolvedValue({ ...SHOP, accuracy: 1400 });
    const user = await show(null);
    expect(screen.getByRole("button", { name: "Start here" })).toBeDisabled();
    expect(readDevicePosition).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Use my current location" }));
    expect(await screen.findByText("Your location is only roughly known")).toBeInTheDocument();
    expect(readDevicePosition).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "Start here" }));
    expect(onConfirm).toHaveBeenCalledWith(SHOP);
});

test("a refused location points to the other ways", async () => {
    vi.mocked(readDevicePosition).mockRejectedValue(new DevicePositionError("denied"));
    const user = await show();
    await user.click(screen.getByRole("button", { name: "Use my current location" }));
    expect(await screen.findByText(/Your browser blocks the location.*enter the address instead/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Click on the map" }));
    expect(screen.queryByText(/Your browser blocks the location/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start here" }));
    expect(onConfirm).toHaveBeenCalledWith(SHOP);
});

test("an address puts the vehicle there", async () => {
    vi.mocked(searchPlaces).mockResolvedValue([{ id: "1", title: "Kashmir Road", detail: "Gujranwala", address: "Kashmir Road, Gujranwala", ...SHOP }]);
    const user = await show();
    await user.click(screen.getByRole("button", { name: "Enter the address" }));
    await user.type(screen.getByRole("combobox", { name: "Address" }), "Kashmir");
    await user.click(await screen.findByRole("option", { name: /Kashmir Road/ }));
    expect(screen.getByText("32.14597, 74.20575")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start here" }));
    expect(onConfirm).toHaveBeenCalledWith(SHOP);
});

test("a place outside the service area is pointed out before it is used", async () => {
    const user = await show(FAR_AWAY);
    expect(screen.getByText(/outside the service area, so no order reaches the vehicle/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Click on the map" }));
    expect(screen.queryByText(/outside the service area/)).not.toBeInTheDocument();
});
