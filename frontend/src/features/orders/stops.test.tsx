import { zodResolver } from "@hookform/resolvers/zod";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useForm } from "react-hook-form";

import type { LngLat } from "@/features/map/geometry";
import { addressAt, type FoundAddress, searchPlaces } from "@/features/places/api";
import { DevicePositionError, readDevicePosition } from "@/features/places/device-position";
import type { NewOrder } from "@/types/api";

import { StopCard } from "./stop-card";
import { EMPTY_STOP, type OrderFields, orderSchema, toNewOrder } from "./stops-form";
import { useStops } from "./use-stops";

vi.mock("@/features/places/api", () => ({ canSearchPlaces: true, addressAt: vi.fn(), searchPlaces: vi.fn() }));
vi.mock("@/features/places/device-position", async (original) => ({
    ...(await original<typeof import("@/features/places/device-position")>()), readDevicePosition: vi.fn(),
}));

const HOME = { lng: 74.19171, lat: 32.1742, accuracy: 24 };
const SHOP = { lng: 74.20575, lat: 32.14597 };
const onOrder = vi.fn<(order: NewOrder) => void>();

/** The order form without its map: these buttons do what clicks on the map do. */
function Form() {
    const form = useForm<OrderFields>({
        resolver: zodResolver(orderSchema), defaultValues: { pickup: EMPTY_STOP, dropoff: EMPTY_STOP, description: "", delivery_instructions: "" },
    });
    const stops = useStops(form);
    const { errors } = form.formState;
    const clicks: [string, LngLat][] = [["Map: home", HOME], ["Map: shop", SHOP]];
    return (
        <form onSubmit={form.handleSubmit((fields) => onOrder(toNewOrder(fields)))}>
            <StopCard kind="pickup" stops={stops} error={errors.pickup?.address?.message} />
            <StopCard kind="dropoff" stops={stops} error={errors.dropoff?.address?.message} />
            {clicks.map(([name, point]) => <button key={name} type="button" onClick={() => stops.movePin(stops.active, point)}>{name}</button>)}
            <button type="button" onClick={() => stops.movePin("pickup", SHOP)}>Drag the pickup</button>
            <button type="submit">Place order</button>
        </form>
    );
}

function show() {
    render(<QueryClientProvider client={new QueryClient()}><Form /></QueryClientProvider>);
    const user = userEvent.setup();
    const card = (name: "Pickup" | "Drop-off") => within(screen.getByRole("region", { name }));
    return { user, card, press: (name: string | RegExp) => user.click(screen.getByRole("button", { name })) };
}
const address = () => screen.getByLabelText("Address");
const confirmed = (text: string, rough = false): FoundAddress => ({ text, rough });

beforeEach(() => {
    onOrder.mockReset();
    vi.mocked(readDevicePosition).mockReset().mockResolvedValue(HOME);
    vi.mocked(addressAt).mockReset().mockResolvedValue(confirmed("Trust Plaza, Civil Lines"));
    vi.mocked(searchPlaces).mockReset().mockResolvedValue([{ id: "1", title: "Kashmir Road", detail: "Gujranwala", address: "Kashmir Road, Gujranwala", ...SHOP }]);
});

test("the device is asked only after a click, and fills only the stop that was chosen", async () => {
    const { card, press, user } = show();
    expect(readDevicePosition).not.toHaveBeenCalled();
    await press("Choose the drop-off");
    await user.click(card("Drop-off").getByRole("button", { name: "Use my current location" }));
    await waitFor(() => expect(address()).toHaveValue("Trust Plaza, Civil Lines"));
    expect(screen.getByText(/accurate to about 24 m/)).toBeInTheDocument();
    expect(readDevicePosition).toHaveBeenCalledTimes(1);
    expect(card("Pickup").queryByText(/32\.17420/)).not.toBeInTheDocument();
    await press("Confirm the drop-off");
    expect(card("Drop-off").getByText("Confirmed")).toBeInTheDocument();
});

test("an order needs two confirmed places and sends exactly their coordinates", async () => {
    const { press, user } = show();
    await press("Use my current location");
    await waitFor(() => expect(screen.getByRole("button", { name: "Confirm the pickup" })).toBeEnabled());
    await press("Place order");
    expect(await screen.findByText("Check the pickup and confirm it.")).toBeInTheDocument();
    expect(onOrder).not.toHaveBeenCalled();

    await user.type(address(), ", second floor");
    await press("Confirm the pickup");
    await press("Enter the address");
    await user.type(address(), "Kashmir");
    await user.click(await screen.findByRole("option", { name: /Kashmir Road/ }));
    await press("Confirm the drop-off");
    await press("Place order");
    await waitFor(() => expect(onOrder).toHaveBeenCalledWith({
        pickup_address: "Trust Plaza, Civil Lines, second floor", pickup_latitude: "32.174200", pickup_longitude: "74.191710",
        dropoff_address: "Kashmir Road, Gujranwala", dropoff_latitude: "32.145970", dropoff_longitude: "74.205750",
        description: "", delivery_instructions: "",
    }));
});

test.each(["denied", "timeout", "unavailable", "unsupported"] as const)("%s: the customer learns why and takes another way", async (problem) => {
    vi.mocked(readDevicePosition).mockRejectedValue(new DevicePositionError(problem));
    const { press } = show();
    await press("Use my current location");
    expect(await screen.findByText(/Choose the place on the map or enter the address instead/)).toHaveTextContent(new DevicePositionError(problem).message);
    await press("Map: shop");
    await waitFor(() => expect(address()).toHaveValue("Trust Plaza, Civil Lines"));
    await press("Confirm the pickup");
    expect(screen.getByText("Confirmed")).toBeInTheDocument();
});

test("a rough position warns, and the pin can be moved to the exact place", async () => {
    vi.mocked(readDevicePosition).mockResolvedValue({ ...HOME, accuracy: 1400 });
    vi.mocked(addressAt).mockResolvedValueOnce(confirmed("Civil Lines, Gujranwala", true));
    const { press } = show();
    await press("Use my current location");
    expect(await screen.findByText("Your location is only roughly known")).toBeInTheDocument();
    expect(screen.getByText(/It can be 1.4 km away/)).toBeInTheDocument();
    expect(await screen.findByText(/Only the area is known/)).toBeInTheDocument();
    await press("Drag the pickup");
    await waitFor(() => expect(address()).toHaveValue("Trust Plaza, Civil Lines"));
    expect(screen.queryByText("Your location is only roughly known")).not.toBeInTheDocument();
    expect(screen.getByText(/32\.14597, 74\.20575/)).toBeInTheDocument();
});

test("without an answer for the address the customer writes it, and nothing is made up", async () => {
    vi.mocked(addressAt).mockRejectedValueOnce(new Error("503"));
    const { press, user } = show();
    await press("Use my current location");
    expect(await screen.findByText(/The address search doesn't answer/)).toBeInTheDocument();
    expect(address()).toHaveValue("");
    expect(screen.getByRole("button", { name: "Confirm the pickup" })).toBeDisabled();
    await user.type(address(), "Blue gate behind the mosque");
    // These are the customer's own words, not a search.
    expect(searchPlaces).not.toHaveBeenCalled();
    // The pin moves a little, but these words are worth more than a name from a map.
    await press("Drag the pickup");
    expect(address()).toHaveValue("Blue gate behind the mosque");
    expect(screen.getByText(/Check that your address still fits/)).toBeInTheDocument();
    // The current location is a new place, so its own address counts.
    await press("Use my current location");
    await waitFor(() => expect(address()).toHaveValue("Trust Plaza, Civil Lines"));
});

test("a confirmed place changes only after the customer has said so", async () => {
    const { card, press } = show();
    await press("Map: home");
    await waitFor(() => expect(screen.getByRole("button", { name: "Confirm the pickup" })).toBeEnabled());
    await press("Confirm the pickup");
    vi.mocked(addressAt).mockResolvedValue(confirmed("Kashmir Road"));
    await press("Drag the pickup");
    expect(card("Pickup").getByText("Trust Plaza, Civil Lines")).toBeInTheDocument();
    expect(card("Pickup").getByText(/32\.17420/)).toBeInTheDocument();

    await press("Change the pickup");
    await press("Drag the pickup");
    await waitFor(() => expect(address()).toHaveValue("Kashmir Road"));
    expect(card("Pickup").queryByText("Confirmed")).not.toBeInTheDocument();
});

test("a late answer never replaces a newer place", async () => {
    let late: (found: FoundAddress) => void = () => {};
    vi.mocked(addressAt).mockImplementationOnce(() => new Promise((resolve) => {
        late = resolve;
    })).mockResolvedValueOnce(confirmed("Kashmir Road"));
    const { press } = show();
    await press("Map: home");
    await press("Map: shop");
    await waitFor(() => expect(address()).toHaveValue("Kashmir Road"));
    late(confirmed("Trust Plaza, Civil Lines"));
    await press("Confirm the pickup");
    expect(screen.getByText("Kashmir Road")).toBeInTheDocument();
    expect(vi.mocked(addressAt).mock.calls[0]![1].aborted).toBe(true);
});

test("two stops at the same place are refused", async () => {
    const { press } = show();
    for (const name of ["pickup", "drop-off"]) {
        await press("Map: home");
        await waitFor(() => expect(screen.getByRole("button", { name: `Confirm the ${name}` })).toBeEnabled());
        await press(`Confirm the ${name}`);
    }
    await press("Place order");
    expect(await screen.findByText("Pickup and drop-off are the same place.")).toBeInTheDocument();
    expect(onOrder).not.toHaveBeenCalled();
});
