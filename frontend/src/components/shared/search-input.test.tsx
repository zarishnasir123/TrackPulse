import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, useTransition } from "react";

import { SearchInput } from "./search-input";

function List() {
    const [search, setSearch] = useState("");
    // The router updates the address in a transition, so the new value arrives later than the report.
    const [, startTransition] = useTransition();
    return (
        <>
            <SearchInput label="Search" value={search} onSearch={(text) => startTransition(() => setSearch(text))} />
            <p>searching for “{search}”</p>
            <button type="button" onClick={() => setSearch("")}>Clear the filters</button>
        </>
    );
}

test("typing on after a first result keeps the focus and every letter", async () => {
    const user = userEvent.setup();
    render(<List />);
    const field = screen.getByRole("searchbox", { name: "Search" });
    await user.type(field, "Mod");
    await screen.findByText("searching for “Mod”");
    await user.keyboard("el Town");
    expect(field).toHaveFocus();
    expect(field).toHaveValue("Model Town");
    await screen.findByText("searching for “Model Town”");

    await user.click(screen.getByRole("button", { name: "Clear the filters" }));
    await waitFor(() => expect(field).toHaveValue(""));
});
