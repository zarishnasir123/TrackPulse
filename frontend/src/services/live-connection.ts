import type { LiveTicket } from "@/types/api";

import { ApiError, http } from "./api-client";
import { config } from "./env";
import { type LiveMessage, parseLiveMessage } from "./live-messages";

const FIRST_RETRY_MS = 1000;
const LONGEST_RETRY_MS = 30_000;

export type LiveState = "connecting" | "live" | "reconnecting" | "refused" | "closed";

interface Listener {
    onMessage(message: LiveMessage): void;
    onState(state: LiveState): void;
}

/**
 * Keeps one WebSocket open until it is stopped or the server refuses a ticket.
 *
 * Every attempt needs a new one-time ticket. So the server checks the permission again each time
 * the connection was lost, and no access token ever appears in a URL.
 */
export class LiveConnection {
    private socket: WebSocket | null = null;
    private opening = false;
    private stopped = false;
    private failures = 0;
    private retryTimer: ReturnType<typeof setTimeout> | undefined;
    private silenceTimer: ReturnType<typeof setTimeout> | undefined;

    constructor(
        private readonly ticketPath: string,
        private readonly listener: Listener,
    ) {}

    start() {
        window.addEventListener("online", this.open);
        window.addEventListener("offline", this.disconnect);
        this.listener.onState("connecting");
        void this.open();
    }

    stop(reason: "closed" | "refused" = "closed") {
        if (this.stopped) {
            return;
        }
        this.stopped = true;
        clearTimeout(this.retryTimer);
        clearTimeout(this.silenceTimer);
        window.removeEventListener("online", this.open);
        window.removeEventListener("offline", this.disconnect);
        const socket = this.socket;
        this.socket = null;
        socket?.close();
        this.listener.onState(reason);
    }

    private readonly open = async () => {
        if (this.stopped || this.opening || this.socket) {
            return;
        }
        this.opening = true;
        clearTimeout(this.retryTimer);
        try {
            const { data } = await http.post<LiveTicket>(this.ticketPath);
            if (!this.stopped) {
                this.listen(new WebSocket(this.address(data)), data.refresh_seconds * 3000);
            }
        } catch (error) {
            if (error instanceof ApiError && !error.isTemporary) {
                this.stop("refused");
            } else {
                this.retry();
            }
        } finally {
            this.opening = false;
        }
    };

    /** The browser knows about a lost network long before the connection does. */
    private readonly disconnect = () => {
        const socket = this.socket;
        if (socket) {
            this.lost(socket);
            socket.close();
        }
    };

    private address({ websocket_path, ticket }: LiveTicket) {
        const url = new URL(websocket_path, config.wsBaseUrl || window.location.href);
        url.protocol = url.protocol === "https:" || url.protocol === "wss:" ? "wss:" : "ws:";
        url.searchParams.set("ticket", ticket);
        return url;
    }

    private listen(socket: WebSocket, longestSilence: number) {
        this.socket = socket;
        // The server sends a snapshot regularly. After a long silence the connection is dead, even if
        // the browser has not noticed yet, for example after a change of network.
        const watch = () => {
            clearTimeout(this.silenceTimer);
            this.silenceTimer = setTimeout(() => {
                this.lost(socket);
                socket.close();
            }, longestSilence);
        };
        watch();
        socket.addEventListener("message", ({ data }) => {
            if (this.socket !== socket) {
                return;
            }
            watch();
            this.failures = 0;
            this.listener.onState("live");
            const message = parseLiveMessage(String(data));
            if (message) {
                this.listener.onMessage(message);
                if (message.type === "tracking.ended") {
                    // Nothing follows any more, and another ticket would be refused.
                    this.stop();
                }
            }
        });
        socket.addEventListener("close", () => this.lost(socket));
    }

    private lost(socket: WebSocket) {
        if (this.socket === socket) {
            this.retry();
        }
    }

    private retry() {
        clearTimeout(this.retryTimer);
        clearTimeout(this.silenceTimer);
        this.socket = null;
        if (this.stopped) {
            return;
        }
        this.listener.onState("reconnecting");
        const delay = Math.min(LONGEST_RETRY_MS, FIRST_RETRY_MS * 2 ** this.failures);
        this.failures += 1;
        // Spread the attempts. Otherwise all browsers return in the same moment after an outage.
        this.retryTimer = setTimeout(this.open, delay * (0.5 + Math.random() / 2));
    }
}

interface Channel {
    connection: LiveConnection;
    listeners: Set<Listener>;
    state: LiveState;
    snapshot: LiveMessage | null;
    closing?: ReturnType<typeof setTimeout>;
}

const channels = new Map<string, Channel>();

/**
 * Listen to a live channel. All listeners of the same ticket path share one connection, so a
 * second component or a repeated React effect never opens another one. Call the returned function
 * to leave. The connection closes a moment after the last listener has left.
 */
export function joinChannel(ticketPath: string, listener: Listener) {
    let channel = channels.get(ticketPath);
    if (!channel) {
        const created: Channel = {
            listeners: new Set(),
            state: "connecting",
            snapshot: null,
            connection: new LiveConnection(ticketPath, {
                onMessage(message) {
                    if (message.type.endsWith(".snapshot")) {
                        created.snapshot = message;
                    }
                    created.listeners.forEach((each) => each.onMessage(message));
                },
                onState(state) {
                    if (state === created.state) {
                        return;
                    }
                    created.state = state;
                    if (state === "refused" || state === "closed") {
                        channels.delete(ticketPath);
                    }
                    created.listeners.forEach((each) => each.onState(state));
                },
            }),
        };
        channel = created;
        channels.set(ticketPath, channel);
        channel.connection.start();
    }
    clearTimeout(channel.closing);
    channel.listeners.add(listener);
    listener.onState(channel.state);
    if (channel.snapshot) {
        listener.onMessage(channel.snapshot);
    }

    const joined = channel;
    return () => {
        joined.listeners.delete(listener);
        if (joined.listeners.size === 0) {
            joined.closing = setTimeout(() => joined.connection.stop(), 1000);
        }
    };
}

export function closeAllChannels() {
    for (const channel of [...channels.values()]) {
        clearTimeout(channel.closing);
        channel.connection.stop();
    }
}
