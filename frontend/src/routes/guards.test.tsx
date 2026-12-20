import { act, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";

import { useSession } from "@/features/auth/session";
import { fakeServer, refused, tokenFor } from "@/test/fake-server";
import type { Role } from "@/types/api";

import { GuestArea, OwnHome, RoleArea, SignedInArea } from "./guards";

// The frames are not what is tested here, and they would open a live connection.
vi.mock("@/components/layout/app-shell", async () => {
    const { Outlet } = await import("react-router");
    return { AppShell: Outlet };
});
vi.mock("@/components/layout/auth-layout", () => ({ AuthLayout: () => <p>login form</p> }));

const person = (role: Role) => ({ id: 1, username: "someone", email: "someone@example.test", role });

function visit(address: string, session: Partial<ReturnType<typeof useSession.getState>>) {
    useSession.setState({ status: "signed-out", user: null, notice: null, mayResume: true, ...session });
    const router = createMemoryRouter([
        { element: <GuestArea />, children: [{ path: "/login", element: null }] },
        {
            element: <SignedInArea />,
            children: [
                { index: true, element: <OwnHome /> },
                { path: "customer", element: <RoleArea roles={["CUSTOMER"]} />, children: [{ path: "*", element: <p>customer page</p> }, { index: true, element: <p>customer home</p> }] },
                { path: "rider", element: <RoleArea roles={["RIDER"]} />, children: [{ index: true, element: <p>rider home</p> }] },
                { path: "dispatch", element: <RoleArea roles={["DISPATCHER", "ADMIN"]} />, children: [{ index: true, element: <p>dispatcher home</p> }] },
            ],
        },
    ], { initialEntries: [address] });
    render(<RouterProvider router={router} />);
    return router;
}

test.each([["CUSTOMER", "customer home"], ["RIDER", "rider home"], ["DISPATCHER", "dispatcher home"], ["ADMIN", "dispatcher home"]] as const)(
    "a %s lands on the own home page, also from a page of somebody else", (role, home) => {
        visit(role === "CUSTOMER" ? "/dispatch" : "/customer/orders/5", { status: "signed-in", user: person(role) });
        expect(screen.getByText(home)).toBeInTheDocument();
    },
);

test("after signing in the visitor continues where they wanted to go", async () => {
    const router = visit("/customer/orders/5", {});
    expect(screen.getByText("login form")).toBeInTheDocument();
    useSession.setState({ status: "signed-in", user: person("CUSTOMER") });
    expect(await screen.findByText("customer page")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/customer/orders/5");
});

test("after somebody signed out on purpose, the next user starts at home", async () => {
    const router = visit("/customer/orders/5", { mayResume: false });
    useSession.setState({ status: "signed-in", user: person("CUSTOMER") });
    expect(await screen.findByText("customer home")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/customer");
});

test("a server that does not answer signs nobody out, and the page continues by itself", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let up = false;
    const server = fakeServer({
        "POST /api/auth/refresh/": () => (up ? { status: 200, data: { access_token: tokenFor(1) } } : refused(429, "rate_limited")),
        "GET /api/auth/me/": () => ({ status: 200, data: { user: person("RIDER") } }),
    });
    visit("/rider", { status: "unreachable" });
    expect(screen.getByText("TrackPulse can't be reached")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(8000));
    expect(screen.getByText(/Message of rate_limited/)).toBeInTheDocument();
    up = true;
    await act(() => vi.advanceTimersByTimeAsync(8000));
    expect(await screen.findByText("rider home")).toBeInTheDocument();
    expect(server.count("POST /api/auth/refresh/")).toBe(2);
    vi.useRealTimers();
});
