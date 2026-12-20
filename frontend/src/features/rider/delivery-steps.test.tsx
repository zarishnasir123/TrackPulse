import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";

import { queryClient } from "@/app/query-client";
import { setAccessToken } from "@/services/api-client";
import { fakeServer, refused, tokenFor } from "@/test/fake-server";
import type { RiderAction, RiderDelivery } from "@/types/api";

import { NextStep } from "./delivery-steps";

const delivery = (...available_actions: RiderAction[]) => ({ id: 7, order_id: 9, status: "IN_TRANSIT", available_actions }) as RiderDelivery;

function show(...actions: RiderAction[]) {
    setAccessToken(tokenFor(5));
    render(
        <QueryClientProvider client={queryClient}><MemoryRouter><NextStep delivery={delivery(...actions)} /></MemoryRouter></QueryClientProvider>,
    );
    return userEvent.setup();
}

test("a rider who is too far away learns how far", async () => {
    const user = show("arrive-dropoff", "report-exception");
    fakeServer({
        "POST /api/rider/deliveries/7/arrive-dropoff/": () =>
            refused(409, "outside_dropoff_geofence", { distance_meters: ["1240.55"], allowed_radius_meters: ["100"] }),
    });
    await user.click(screen.getByRole("button", { name: "I am at the destination" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You are still 1.2 km away. Come within 100 metres.");
});

test("a wrong handover code is cleared and the attempts are counted down", async () => {
    const user = show("complete", "report-exception");
    const server = fakeServer({
        "POST /api/rider/deliveries/7/complete/": () => refused(409, "invalid_otp", { remaining_attempts: ["1"] }),
    });
    const field = screen.getByLabelText("Handover code");
    await user.type(field, "12a45");
    await user.click(screen.getByRole("button", { name: "Complete the delivery" }));
    expect(await screen.findByText("The code has six digits.")).toBeInTheDocument();
    expect(server.count("POST /api/rider/deliveries/7/complete/")).toBe(0);

    await user.clear(field);
    await user.type(field, "123456");
    await user.click(screen.getByRole("button", { name: "Complete the delivery" }));
    expect(await screen.findByText("This code is wrong. One attempt is left.")).toBeInTheDocument();
    expect(field).toHaveValue("");
});

test("after a reported problem the rider has nothing to press", () => {
    show();
    expect(screen.getByText("Wait for the dispatcher")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
});
