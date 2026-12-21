import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { config } from "@/services/env";

import { MapStylePicker } from "./map-style-picker";
import { markBroken, useMapStyle } from "./map-styles";

const { satellite } = config.mapStyles;

async function open() {
    const user = userEvent.setup();
    render(<><MapStylePicker /><p>Somewhere else</p></>);
    await user.click(screen.getByRole("button", { name: /^Map type/ }));
    return user;
}

beforeEach(() => useMapStyle.setState({ chosen: "standard", broken: {} }));
afterEach(() => {
    config.mapStyles.satellite = satellite;
});

test("three maps to choose from, also with the keyboard alone", async () => {
    const user = await open();
    expect(screen.getAllByRole("radio").map((item) => item.textContent)).toEqual(["Standard", "Satellite", "Dark"]);
    expect(screen.getByRole("radio", { name: "Standard" })).toBeChecked();
    screen.getByRole("radio", { name: "Standard" }).focus();
    // Like a finger on a real key, which stays down for a moment.
    await user.keyboard("{ArrowRight>}");
    await waitFor(() => expect(screen.getByRole("radio", { name: "Satellite" })).toBeChecked());
    await user.keyboard("{/ArrowRight}");
    expect(useMapStyle.getState().chosen).toBe("satellite");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("radio")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Map type: Satellite" })).toHaveFocus();
});

test("a click somewhere else closes it without a change", async () => {
    const user = await open();
    await user.click(screen.getByText("Somewhere else"));
    await waitFor(() => expect(screen.queryByRole("radio")).not.toBeInTheDocument());
    expect(useMapStyle.getState().chosen).toBe("standard");
});

test("a map that is not set up can't be chosen, one that did not work can be tried again", async () => {
    config.mapStyles.satellite = "";
    const user = await open();
    expect(screen.getByRole("radio", { name: /Satellite.*Not set up/ })).toBeDisabled();
    await user.keyboard("{Escape}");

    config.mapStyles.satellite = satellite;
    useMapStyle.setState({ chosen: "satellite" });
    markBroken("satellite");
    await user.click(screen.getByRole("button", { name: "Map type: Standard" }));
    await user.click(screen.getByRole("radio", { name: /Satellite.*Not available/ }));
    expect(useMapStyle.getState()).toEqual({ chosen: "satellite", broken: { satellite: undefined } });
});
