import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";

import { fakeServer, refused } from "@/test/fake-server";

import { Component as LoginPage } from "./login-page";
import { Component as RegisterPage } from "./register-page";
import { useSession } from "./session";

const REGISTER = "POST /api/auth/register/";
const LOGIN = "POST /api/auth/login/";
const created = { status: 201, data: { user: { id: 7, username: "sana", email: "sana@example.test", role: "CUSTOMER" } } };

/** Where the app is, and what it remembers about the way there. */
function Address() {
    const { pathname, state } = useLocation();
    return <output aria-label="Address">{pathname} {JSON.stringify(state)}</output>;
}

async function register(from?: string) {
    useSession.setState({ status: "signed-out", user: null, notice: null });
    render(
        <MemoryRouter initialEntries={[{ pathname: "/register", state: from ? { from: { pathname: from } } : null }]}>
            <Routes>
                <Route path="/register" element={<RegisterPage />} />
                <Route path="/login" element={<LoginPage />} />
            </Routes>
            <Address />
        </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Username"), "sana");
    await user.type(screen.getByLabelText("Email"), "sana@example.test");
    await user.type(screen.getByLabelText("Password"), "parcel-to-lahore");
    await user.type(screen.getByLabelText("Repeat the password"), "parcel-to-lahore");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    return user;
}

test("a new account leads to the login page, and only the password is still needed", async () => {
    const server = fakeServer({ [REGISTER]: () => created });
    await register();
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByText("Your account is ready")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("sana@example.test");
    expect(screen.getByLabelText("Password")).toHaveFocus();
    expect(server.count(REGISTER)).toBe(1);
    // No session is started by registering.
    expect(server.count(LOGIN)).toBe(0);
    expect(useSession.getState()).toMatchObject({ status: "signed-out", user: null });
});

test("the page that was asked for before is still the goal after signing in", async () => {
    fakeServer({ [REGISTER]: () => created });
    await register("/customer/new");
    await screen.findByRole("heading", { name: "Sign in" });
    expect(screen.getByLabelText("Address")).toHaveTextContent('/login {"from":{"pathname":"/customer/new"},"registered":"sana@example.test"}');
});

test("a refused registration stays on the form and says why", async () => {
    const server = fakeServer({ [REGISTER]: () => refused(400, "validation_error", { email: ["A user with that email already exists."] }) });
    await register();
    expect(await screen.findByText("A user with that email already exists.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Create your account" })).toBeInTheDocument();
    expect(server.count(LOGIN)).toBe(0);
});
