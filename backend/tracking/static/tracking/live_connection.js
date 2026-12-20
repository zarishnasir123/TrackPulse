(() => {
    "use strict";

    const firstRetry = 1000;
    const longestRetry = 30000;

    // Keeps one WebSocket open until stop() is called. Every attempt needs a new one-time ticket,
    // so the server checks the permission again each time the connection was lost.
    //   requestTicket  returns the ticket, returns null if access is refused, or throws to try again later
    //   onMessage      gets every message as an object
    //   onState        gets "connecting", "live", "reconnecting" or the reason for the end
    function connectLive({ requestTicket, onMessage, onState }) {
        let socket;
        let opening = false;
        let stopped = false;
        let failures = 0;
        let retryTimer;
        let silenceTimer;

        function stop(reason = "stopped") {
            if (stopped) {
                return;
            }
            stopped = true;
            clearTimeout(retryTimer);
            clearTimeout(silenceTimer);
            window.removeEventListener("online", open);
            const current = socket;
            socket = undefined;
            current?.close();
            onState(reason);
        }

        function retry() {
            clearTimeout(retryTimer);
            clearTimeout(silenceTimer);
            socket = undefined;
            if (stopped) {
                return;
            }
            onState("reconnecting");
            const delay = Math.min(longestRetry, firstRetry * 2 ** failures);
            failures += 1;
            // Spread the attempts. Otherwise all browsers return in the same moment after an outage.
            retryTimer = setTimeout(open, delay * (0.5 + Math.random() / 2));
        }

        function lost(current) {
            if (socket === current) {
                retry();
            }
        }

        async function open() {
            if (stopped || opening || socket) {
                return;
            }
            opening = true;
            clearTimeout(retryTimer);
            try {
                const access = await requestTicket();
                if (stopped) {
                    return;
                }
                if (!access) {
                    stop("refused");
                    return;
                }
                const url = new URL(access.websocket_path, window.location.href);
                url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
                url.searchParams.set("ticket", access.ticket);
                listen(new WebSocket(url), access.refresh_seconds * 3000);
            } catch {
                retry();
            } finally {
                opening = false;
            }
        }

        function listen(current, longestSilence) {
            socket = current;
            // The server sends a snapshot regularly. After a long silence the connection is dead,
            // even if the browser has not noticed, for example after a change of network.
            const watch = () => {
                clearTimeout(silenceTimer);
                silenceTimer = setTimeout(() => {
                    lost(current);
                    current.close();
                }, longestSilence);
            };
            watch();
            current.addEventListener("message", ({ data }) => {
                if (socket !== current) {
                    return;
                }
                watch();
                failures = 0;
                onState("live");
                onMessage(JSON.parse(data));
            });
            current.addEventListener("close", () => lost(current));
        }

        window.addEventListener("online", open);
        onState("connecting");
        open();
        return { stop };
    }

    window.trackPulseLive = Object.freeze({ connectLive });
})();
