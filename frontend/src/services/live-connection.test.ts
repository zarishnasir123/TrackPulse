import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fakeServer, refused } from "@/test/fake-server";

import { closeAllChannels, joinChannel, type LiveState } from "./live-connection";
import type { LiveMessage } from "./live-messages";

const PATH = "/api/live/updates/ticket/";
const TICKET = `POST ${PATH}`;

class FakeSocket extends EventTarget {
    static opened: FakeSocket[] = [];
    closed = false;

    constructor(readonly url: URL) {
        super();
        FakeSocket.opened.push(this);
    }

    close() {
        this.closed = true;
    }

    /** The server closes the connection, or it breaks. */
    drop() {
        this.dispatchEvent(new Event("close"));
    }

    receive(message: unknown) {
        this.dispatchEvent(new MessageEvent("message", { data: typeof message === "string" ? message : JSON.stringify(message) }));
    }
}

const snapshot = (unread_count: number) => ({ type: "updates.snapshot", unread_count });

describe("live connection", () => {
    let tickets = 0;

    beforeEach(() => {
        vi.useFakeTimers();
        vi.stubGlobal("WebSocket", FakeSocket);
        FakeSocket.opened = [];
        tickets = 0;
    });

    afterEach(() => {
        closeAllChannels();
        vi.useRealTimers();
        vi.unstubAllGlobals();
    });

    function serve() {
        return fakeServer({
            [TICKET]: () => ({
                status: 201,
                data: { ticket: `t${++tickets}`, websocket_path: "/ws/updates/", expires_in: 30, refresh_seconds: 15 },
            }),
        });
    }

    function listen() {
        const states: LiveState[] = [];
        const messages: LiveMessage[] = [];
        const leave = joinChannel(PATH, { onMessage: (m) => messages.push(m), onState: (s) => states.push(s) });
        return { states, messages, leave };
    }

    const settle = () => vi.advanceTimersByTimeAsync(0);

    it("asks for no further ticket after the delivery has ended", async () => {
        const server = serve();
        const { states, messages } = listen();
        await settle();
        const ended = { type: "tracking.ended", delivery_id: 7, status: "DELIVERED" };
        FakeSocket.opened[0]!.receive(ended);
        FakeSocket.opened[0]!.drop();
        await vi.advanceTimersByTimeAsync(60_000);
        expect(messages).toEqual([ended]);
        expect(states.at(-1)).toBe("closed");
        expect(server.count(TICKET)).toBe(1);
    });

    it("notices a lost network at once and returns as soon as it is back", async () => {
        serve();
        const { states } = listen();
        await settle();
        FakeSocket.opened[0]!.receive(snapshot(0));
        window.dispatchEvent(new Event("offline"));
        expect(states.at(-1)).toBe("reconnecting");
        expect(FakeSocket.opened[0]!.closed).toBe(true);
        window.dispatchEvent(new Event("online"));
        await settle();
        FakeSocket.opened[1]!.receive(snapshot(0));
        expect(states.at(-1)).toBe("live");
    });

    it("opens the address of the ticket and passes valid messages on", async () => {
        serve();
        const { states, messages } = listen();
        await settle();
        const [socket] = FakeSocket.opened;
        expect(String(socket!.url)).toBe("ws://localhost:3000/ws/updates/?ticket=t1");
        socket!.receive(snapshot(3));
        socket!.receive("not json");
        socket!.receive({ type: "something.new" });
        expect(messages).toEqual([snapshot(3)]);
        expect(states).toEqual(["connecting", "live"]);
    });

    it("shares one connection and gives a late listener the latest snapshot", async () => {
        const server = serve();
        const first = listen();
        const second = listen();
        await settle();
        FakeSocket.opened[0]!.receive(snapshot(1));
        FakeSocket.opened[0]!.receive(snapshot(2));
        const late = listen();
        expect(late.messages).toEqual([snapshot(2)]);
        expect(second.messages).toEqual(first.messages);
        expect(server.count(TICKET)).toBe(1);
    });

    it("survives a listener that leaves and returns at once, as React does in development", async () => {
        serve();
        listen().leave();
        listen();
        await vi.advanceTimersByTimeAsync(5000);
        expect(FakeSocket.opened).toHaveLength(1);
        expect(FakeSocket.opened[0]!.closed).toBe(false);
    });

    it("closes the connection after the last listener has left", async () => {
        serve();
        const { leave } = listen();
        await settle();
        leave();
        await vi.advanceTimersByTimeAsync(1100);
        expect(FakeSocket.opened[0]!.closed).toBe(true);
    });

    it("reconnects with a new ticket and waits longer after every failure", async () => {
        vi.spyOn(Math, "random").mockReturnValue(1);
        serve();
        const { states } = listen();
        await settle();
        for (const [number, delay] of [1000, 2000, 4000].entries()) {
            FakeSocket.opened[number]!.drop();
            await vi.advanceTimersByTimeAsync(delay - 1);
            expect(FakeSocket.opened).toHaveLength(number + 1);
            await vi.advanceTimersByTimeAsync(1);
            expect(FakeSocket.opened).toHaveLength(number + 2);
        }
        expect(new Set(FakeSocket.opened.map(({ url }) => url.searchParams.get("ticket"))).size).toBe(4);
        expect(states.at(-1)).toBe("reconnecting");
        // A message proves that the connection works, so the next failure starts with a short wait again.
        FakeSocket.opened[3]!.receive(snapshot(0));
        FakeSocket.opened[3]!.drop();
        await vi.advanceTimersByTimeAsync(1000);
        expect(FakeSocket.opened).toHaveLength(5);
    });

    it("replaces a connection that has gone silent", async () => {
        serve();
        listen();
        await settle();
        FakeSocket.opened[0]!.receive(snapshot(0));
        await vi.advanceTimersByTimeAsync(44_000);
        expect(FakeSocket.opened).toHaveLength(1);
        await vi.advanceTimersByTimeAsync(3000);
        expect(FakeSocket.opened).toHaveLength(2);
        expect(FakeSocket.opened[0]!.closed).toBe(true);
    });

    it("stops for good when the server refuses a ticket", async () => {
        const server = fakeServer({ [TICKET]: () => refused(409, "tracking_ended") });
        const { states } = listen();
        await vi.advanceTimersByTimeAsync(60_000);
        expect(states.at(-1)).toBe("refused");
        expect(server.count(TICKET)).toBe(1);
        expect(FakeSocket.opened).toHaveLength(0);
    });

    it("keeps trying while tickets are unavailable", async () => {
        const server = fakeServer({ [TICKET]: () => refused(503, "live_tracking_unavailable") });
        const { states } = listen();
        await vi.advanceTimersByTimeAsync(10_000);
        expect(states.at(-1)).toBe("reconnecting");
        expect(server.count(TICKET)).toBeGreaterThan(2);
    });
});
