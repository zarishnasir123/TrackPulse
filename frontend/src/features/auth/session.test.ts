import { beforeEach, describe, expect, it, vi } from "vitest";

import { queryClient } from "@/app/query-client";
import { hasAccessToken, http } from "@/services/api-client";
import { fakeServer, refused, tokenFor } from "@/test/fake-server";

import { onSignedOut, restoreSession, signIn, signOut, useSession } from "./session";

const user = { id: 5, username: "sana", email: "sana@example.com", role: "CUSTOMER" };
const REFRESH = "POST /api/auth/refresh/";

describe("session", () => {
    beforeEach(() => {
        useSession.setState({ status: "restoring", user: null, notice: null });
        queryClient.clear();
    });

    it("continues after a reload with the refresh cookie", async () => {
        fakeServer({
            [REFRESH]: () => ({ status: 200, data: { access_token: tokenFor(5) } }),
            "GET /api/auth/me/": () => ({ status: 200, data: { user } }),
        });
        await restoreSession();
        expect(useSession.getState()).toMatchObject({ status: "signed-in", user });
    });

    it("shows the login page without a notice if there was no session", async () => {
        fakeServer({ [REFRESH]: () => refused(401, "invalid_refresh_token") });
        await restoreSession();
        expect(useSession.getState()).toMatchObject({ status: "signed-out", notice: null });
    });

    it("does not sign anybody out just because the server is unreachable", async () => {
        fakeServer({ [REFRESH]: () => new Error("offline") });
        await restoreSession();
        expect(useSession.getState().status).toBe("unreachable");
    });

    it("forgets everything about the user when the server ends the session", async () => {
        fakeServer({
            "POST /api/auth/login/": () => ({ status: 200, data: { access_token: tokenFor(5), user } }),
            "GET /api/orders/": () => refused(401, "authentication_required"),
            [REFRESH]: () => refused(401, "invalid_refresh_token"),
        });
        await signIn("sana@example.com", "secret");
        queryClient.setQueryData(["orders"], ["private"]);
        const stopGps = vi.fn();
        const unregister = onSignedOut(stopGps);

        await http.get("/api/orders/").catch(() => {});
        expect(useSession.getState()).toMatchObject({ status: "signed-out", user: null });
        expect(useSession.getState().notice).toContain("session has ended");
        expect(queryClient.getQueryData(["orders"])).toBeUndefined();
        expect(stopGps).toHaveBeenCalledOnce();
        expect(hasAccessToken()).toBe(false);
        unregister();
    });

    it("stays signed in if signing out did not reach the server", async () => {
        fakeServer({
            "POST /api/auth/login/": () => ({ status: 200, data: { access_token: tokenFor(5), user } }),
            "POST /api/auth/logout/": () => new Error("offline"),
        });
        await signIn("sana@example.com", "secret");
        await expect(signOut()).rejects.toMatchObject({ status: 0 });
        expect(useSession.getState().status).toBe("signed-in");
    });

    it("explains a wrong password and does not try to renew a token for it", async () => {
        const server = fakeServer({ "POST /api/auth/login/": () => refused(401, "invalid_credentials") });
        await expect(signIn("sana@example.com", "wrong")).rejects.toMatchObject({ code: "invalid_credentials" });
        expect(server.count(REFRESH)).toBe(0);
    });
});
