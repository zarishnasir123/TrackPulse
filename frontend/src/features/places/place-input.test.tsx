import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import type { PlaceMatch } from "./api";
import { PlaceInput } from "./place-input";

const { searchPlaces } = vi.hoisted(() => ({ searchPlaces: vi.fn() }));
vi.mock("./api", () => ({ canSearchPlaces: true, searchPlaces }));

const match = (title: string): PlaceMatch => ({ id: title, title, detail: "Gujranwala", address: `${title}, Gujranwala`, lng: 74.19, lat: 32.17 });

function Form({ onPlace }: { onPlace: (place: PlaceMatch) => void }) {
    const [text, setText] = useState("");
    return <PlaceInput aria-label="Pickup" value={text} onText={setText} onPlace={onPlace} />;
}

function show() {
    const onPlace = vi.fn();
    render(<QueryClientProvider client={new QueryClient()}><Form onPlace={onPlace} /></QueryClientProvider>);
    return { onPlace, user: userEvent.setup(), field: screen.getByRole("combobox", { name: "Pickup" }) };
}

beforeEach(() => void searchPlaces.mockReset());

test("typing asks once, and the keyboard alone can choose", async () => {
    searchPlaces.mockResolvedValue([match("Civil Lines"), match("Civil Hospital")]);
    const { onPlace, user, field } = show();
    await user.type(field, "Civil");
    await screen.findByRole("option", { name: /Civil Hospital/ });
    expect(searchPlaces).toHaveBeenCalledTimes(1);
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Civil Hospital");
    await user.keyboard("{Enter}");
    expect(onPlace).toHaveBeenCalledWith(match("Civil Hospital"));
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
});

test("a search that does not answer points to the map", async () => {
    searchPlaces.mockRejectedValue(new Error("offline"));
    const { user, field } = show();
    await user.type(field, "Model");
    expect(await screen.findByText(/address search doesn't answer/)).toHaveTextContent("Click on the map");
});

test("two letters are not worth a request", async () => {
    const { user, field } = show();
    await user.type(field, "Ci");
    await new Promise((resolve) => setTimeout(resolve, 500));
    await waitFor(() => expect(searchPlaces).not.toHaveBeenCalled());
});
