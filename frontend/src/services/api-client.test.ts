import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeServer, refused, tokenFor } from "@/test/fake-server";

import { ApiError, errorText, http, renewAccessToken, setAccessToken, setSessionOverHandler, tokenUserId } from "./api-client";

const ORDERS = "GET /api/orders/";
const REFRESH = "POST /api/auth/refresh/";

describe("API client", () => {
    const sessionOver = vi.fn();

    beforeEach(() => {
        sessionOver.mockReset();
        setSessionOverHandler(sessionOver);
        setAccessToken("expired");
    });

    /** Accepts only the token that the latest renewal has issued. */
    function serverWithRotation() {
        let issued = 0;
        const server = fakeServer({
            [ORDERS]: ({ headers }) =>
                headers.get("Authorization") === `Bearer fresh-${issued}` && issued > 0
                    ? { status: 200, data: "orders" }
                    : refused(401, "authentication_required"),
            [REFRESH]: async () => {
                await new Promise((done) => setTimeout(done, 5));
                return { status: 200, data: { access_token: `fresh-${++issued}` } };
            },
        });
        return server;
    }

    it("renews an expired token once for any number of simultaneous requests", async () => {
        const server = serverWithRotation();
        const answers = await Promise.all(Array.from({ length: 8 }, () => http.get("/api/orders/")));
        expect(answers.map(({ data }) => data)).toEqual(Array(8).fill("orders"));
        expect(server.count(REFRESH)).toBe(1);
        expect(sessionOver).not.toHaveBeenCalled();
    });

    it("asks for a new token again only after the previous renewal is finished", async () => {
        const server = serverWithRotation();
        await Promise.all([renewAccessToken(), renewAccessToken()]);
        await renewAccessToken();
        expect(server.count(REFRESH)).toBe(2);
    });

    it("ends the session when the refresh token is refused, without a loop", async () => {
        const server = fakeServer({
            [ORDERS]: () => refused(401, "authentication_required"),
            [REFRESH]: () => refused(401, "invalid_refresh_token"),
        });
        await expect(http.get("/api/orders/")).rejects.toMatchObject({ status: 401 });
        expect(sessionOver).toHaveBeenCalledOnce();
        expect(server.count(ORDERS)).toBe(1);
        expect(server.count(REFRESH)).toBe(1);
    });

    it("gives up after one retry if a fresh token is refused as well", async () => {
        const server = fakeServer({
            [ORDERS]: () => refused(401, "authentication_required"),
            [REFRESH]: () => ({ status: 200, data: { access_token: "fresh" } }),
        });
        await expect(http.get("/api/orders/")).rejects.toBeInstanceOf(ApiError);
        expect(server.count(ORDERS)).toBe(2);
    });

    it("keeps the session when the renewal fails for another reason", async () => {
        fakeServer({ [ORDERS]: () => refused(401, "authentication_required"), [REFRESH]: () => new Error("offline") });
        await expect(http.get("/api/orders/")).rejects.toMatchObject({ status: 0, isTemporary: true });
        expect(sessionOver).not.toHaveBeenCalled();
    });

    it("sends a CSRF token with changes only, and a fresh one if it was refused", async () => {
        const tokens = ["old", "new"];
        const server = fakeServer({
            "GET /api/auth/csrf/": () => ({ status: 200, data: { csrf_token: tokens.shift() } }),
            [ORDERS]: () => ({ status: 200 }),
            "POST /api/orders/": ({ headers }) =>
                headers.get("X-CSRFToken") === "new" ? { status: 201, data: "created" } : refused(403, "csrf_failed"),
        });
        await http.get("/api/orders/");
        expect(server.last(ORDERS)?.headers.has("X-CSRFToken")).toBe(false);
        await expect(http.post("/api/orders/", {})).resolves.toMatchObject({ data: "created" });
        expect(server.count("POST /api/orders/")).toBe(2);
    });

    it("turns every failure into a message for people", async () => {
        fakeServer({
            "POST /api/orders/": () => refused(400, "validation_error", { pickup_address: ["This field is required."] }),
            [ORDERS]: () => ({ status: 500, data: "<html>Traceback</html>" }),
        });
        const invalid = await http.post("/api/orders/", {}).catch((error: unknown) => error);
        expect(invalid).toMatchObject({ status: 400, code: "validation_error", isTemporary: false });
        expect(errorText(invalid)).toBe("This field is required.");
        const broken = await http.get("/api/orders/").catch((error: unknown) => error);
        expect(errorText(broken)).toBe("Something went wrong on the server. Try again.");
    });

    it("reads the account of a token and survives nonsense", () => {
        expect(tokenUserId(tokenFor(42))).toBe(42);
        expect(tokenUserId("nonsense")).toBeNull();
        expect(tokenUserId(null)).toBeNull();
    });
});
