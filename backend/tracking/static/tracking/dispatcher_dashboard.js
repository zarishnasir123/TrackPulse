(() => {
    "use strict";

    const byId = (id) => document.getElementById(id);
    const dashboard = byId("dispatcher-dashboard");
    const signIn = byId("dispatcher-sign-in");
    const signInButton = signIn.querySelector("button");
    const signOut = byId("dispatcher-sign-out");
    const feedback = byId("dispatcher-feedback");
    const connection = byId("dispatcher-connection");
    const queue = byId("dispatcher-queue");
    const refresh = byId("dispatcher-refresh");
    const empty = byId("dispatcher-empty");
    const list = byId("dispatcher-exceptions");
    const navigation = byId("dispatcher-pagination");
    const previous = byId("dispatcher-previous");
    const next = byId("dispatcher-next");
    const pageNumber = byId("dispatcher-page-number");
    const fleetPanel = byId("dispatcher-fleet");
    const fleetState = byId("dispatcher-fleet-state");
    const fleetEmpty = byId("dispatcher-fleet-empty");
    const fleetTable = byId("dispatcher-fleet-table");
    const fleetRiders = byId("dispatcher-fleet-riders");
    const { dashboardRequests, dashboardError } = window.trackPulseDashboard;
    const { post, read, withAuthLock } = dashboardRequests(dashboard.dataset.csrfUrl);
    const { connectLive } = window.trackPulseLive;
    const pageSize = 20;
    const fleetStates = {
        connecting: "Connecting", live: "Live", reconnecting: "Reconnecting", refused: "Not available",
    };
    const resolutionLabels = {
        REDISPATCH: "Redispatch delivery",
        RESUME: "Resume delivery",
        RETURN: "Authorize return",
    };

    let bearer;
    let operator;
    let pending = false;
    let page = 1;
    let lastPage = 1;
    let fleet;
    const fleetRows = new Map();

    function readable(value) {
        const text = typeof value === "string" ? value.replaceAll("_", " ").toLowerCase() : "";
        return text ? text[0].toUpperCase() + text.slice(1) : "";
    }

    function status(message, tone = "") {
        connection.textContent = message;
        connection.dataset.tone = tone;
    }

    function notify(message = "", tone = "") {
        feedback.textContent = message;
        feedback.dataset.tone = tone;
    }

    function usable() {
        return operator?.role === "DISPATCHER";
    }

    function updateControls() {
        signInButton.disabled = pending;
        signOut.disabled = pending;
        refresh.disabled = pending;
        previous.disabled = pending || page <= 1;
        next.disabled = pending || page >= lastPage;
        for (const form of list.querySelectorAll("fieldset")) {
            form.disabled = pending;
        }
    }

    function changeIdentity(user) {
        if (user && !Number.isSafeInteger(user.id)) {
            throw new Error("Invalid account response");
        }
        if (operator?.id !== user?.id || operator?.role !== user?.role) {
            list.replaceChildren();
            page = 1;
            lastPage = 1;
            navigation.hidden = true;
            empty.hidden = true;
        }
        if (!user) {
            bearer = undefined;
        }
        operator = user;
        signIn.hidden = Boolean(user);
        signOut.hidden = !user;
        queue.hidden = !usable();
        status(!user ? "Sign-in required" : usable() ? "Checking exceptions" : "Dispatcher account required");
        updateControls();
        followFleet();
    }

    function followFleet() {
        fleetPanel.hidden = !usable();
        if (!usable()) {
            const previous = fleet;
            fleet = undefined;
            previous?.stop();
            showFleet([]);
            return;
        }
        fleet ??= connectLive({
            async requestTicket() {
                const response = await authenticated(() => post(dashboard.dataset.fleetTicketUrl, { bearer }));
                if (!response || [401, 403].includes(response.status)) {
                    return null;
                }
                if (!response.ok) {
                    throw new Error("Ticket request failed");
                }
                return response.json();
            },
            onMessage(message) {
                if (message.type === "fleet.snapshot") {
                    showFleet(message.riders);
                } else if (message.type === "location.update") {
                    moveRider(message);
                }
            },
            onState(state) {
                fleetState.dataset.tone = state === "live" ? "live" : "";
                fleetState.textContent = fleetStates[state] ?? "";
                if (state === "refused") {
                    fleet = undefined;
                }
            },
        });
    }

    function showFleet(riders) {
        const known = new Map(fleetRows);
        fleetRows.clear();
        fleetRiders.replaceChildren(...riders.map((rider) => {
            const row = document.createElement("tr");
            const name = document.createElement("th");
            name.scope = "row";
            name.textContent = rider.username;
            row.append(name);
            appendText(row, "td", rider.is_online ? readable(rider.availability_status) : "Offline");
            const delivery = appendText(row, "td", "");
            const position = appendText(row, "td", "No signal yet");
            const time = appendText(row, "td", "");
            fleetRows.set(rider.rider_id, { delivery, position, time, sequence: 0 });
            showDelivery(rider.rider_id, rider.delivery_id);
            // A position that arrived while the server was reading the snapshot is newer than the snapshot.
            const latest = known.get(rider.rider_id)?.latest;
            const newest = latest && latest.sequence > (rider.location?.sequence ?? 0) ? latest : rider.location;
            if (newest) {
                showSignal(rider.rider_id, newest);
            }
            return row;
        }));
        fleetTable.hidden = riders.length === 0;
        fleetEmpty.hidden = riders.length > 0;
    }

    function showDelivery(riderId, deliveryId) {
        fleetRows.get(riderId).delivery.textContent = deliveryId ? "#" + deliveryId : "None";
    }

    function showSignal(riderId, position) {
        const row = fleetRows.get(riderId);
        row.sequence = position.sequence;
        row.latest = position;
        row.position.textContent = position.latitude.toFixed(5) + ", " + position.longitude.toFixed(5);
        const time = new Date(position.recorded_at).toLocaleTimeString();
        row.time.textContent = position.is_stale ? "Lost since " + time : time;
    }

    function moveRider(update) {
        // A rider who just came online appears with the next snapshot.
        const row = fleetRows.get(update.rider_id);
        if (row && update.sequence > row.sequence) {
            showDelivery(update.rider_id, update.delivery_id);
            showSignal(update.rider_id, update);
        }
    }

    function saveToken(data) {
        if (typeof data.access_token !== "string" || !data.access_token) {
            throw new Error("Invalid token response");
        }
        bearer = data.access_token;
    }

    async function restore() {
        const response = await post(dashboard.dataset.refreshUrl);
        if (response.status === 401) {
            changeIdentity();
            return;
        }
        if (!response.ok) {
            throw new Error("Session refresh failed");
        }
        saveToken(await response.json());
        const identity = await read(dashboard.dataset.meUrl, undefined, bearer);
        if (identity.status === 401) {
            changeIdentity();
            return;
        }
        if (!identity.ok) {
            throw new Error("Account lookup failed");
        }
        changeIdentity((await identity.json()).user);
    }

    async function authenticated(send, { action = false, dispatcherOnly = true } = {}) {
        return withAuthLock(async () => {
            const initialUser = operator?.id;
            let response = await send();
            if (response.status === 401) {
                await restore();
                if (!operator || (dispatcherOnly && !usable()) || (action && initialUser !== operator.id)) {
                    return null;
                }
                response = await send();
                if (response.status === 401) {
                    changeIdentity();
                    return null;
                }
            }
            return response;
        });
    }

    function appendText(parent, tag, value, className) {
        const element = document.createElement(tag);
        element.textContent = value;
        if (className) {
            element.className = className;
        }
        parent.append(element);
        return element;
    }

    function renderException(item) {
        const panel = document.createElement("article");
        panel.className = "panel";
        appendText(panel, "h3", "Delivery #" + item.delivery_id + " · " + readable(item.reason_code));
        appendText(panel, "p", "Status at report · " + readable(item.status_at_report), "metric-label");
        if (item.description) {
            appendText(panel, "p", item.description, "exception-description");
        }

        const actions = item.available_actions.filter((action) => Object.hasOwn(resolutionLabels, action));
        if (!actions.length) {
            return panel;
        }

        const form = document.createElement("form");
        form.method = "post";
        const fields = document.createElement("fieldset");
        fields.className = "offer-actions";
        fields.setAttribute("aria-label", "Resolve delivery #" + item.delivery_id);
        fields.disabled = pending;
        const noteField = document.createElement("div");
        noteField.className = "field";
        const note = document.createElement("textarea");
        note.id = "resolution-note-" + item.id;
        note.name = "reason";
        note.maxLength = 500;
        note.rows = 2;
        const label = appendText(noteField, "label", "Resolution note (optional)");
        label.htmlFor = note.id;
        noteField.append(note);
        fields.append(noteField);
        const buttons = document.createElement("div");
        buttons.className = "offer-buttons";
        for (const action of actions) {
            const button = appendText(buttons, "button", resolutionLabels[action], "button button-secondary");
            button.type = "submit";
            button.value = action;
        }
        fields.append(buttons);
        form.append(fields);
        form.addEventListener("submit", (event) => {
            event.preventDefault();
            const action = event.submitter?.value;
            if (actions.includes(action)) {
                resolve(item.id, action, note.value.trim());
            }
        });
        panel.append(form);
        return panel;
    }

    async function loadQueue() {
        const url = new URL(dashboard.dataset.exceptionListUrl, window.location.origin);
        url.searchParams.set("page", String(page));
        url.searchParams.set("page_size", String(pageSize));
        let response = await authenticated(() => read(url, undefined, bearer));
        if (response?.status === 400 && page > 1) {
            page = 1;
            url.searchParams.set("page", "1");
            response = await authenticated(() => read(url, undefined, bearer));
        }
        if (!response) {
            return;
        }
        if (!response.ok) {
            throw new Error(await dashboardError(response, "Couldn't load delivery exceptions."));
        }
        const data = await response.json();
        if (!Array.isArray(data.results) || !Number.isSafeInteger(data.count)) {
            throw new Error("Invalid exception list response");
        }
        const rows = data.results.map(renderException);
        lastPage = Math.max(1, Math.ceil(data.count / pageSize));
        list.replaceChildren(...rows);
        empty.hidden = rows.length > 0;
        navigation.hidden = lastPage <= 1;
        pageNumber.textContent = "Page " + page + " of " + lastPage;
        status("Exceptions up to date", "live");
    }

    async function perform(task, fallback) {
        if (pending) {
            return;
        }
        pending = true;
        notify();
        updateControls();
        try {
            await task();
        } catch (error) {
            notify(error.message || fallback, "error");
        } finally {
            pending = false;
            updateControls();
        }
    }

    function resolve(id, action, reason) {
        const url = dashboard.dataset.exceptionResolveUrl.replace(/\/0\/resolve\/$/, "/" + id + "/resolve/");
        const body = reason ? { action, reason } : { action };
        perform(async () => {
            const response = await authenticated(() => post(url, { body, bearer }), { action: true });
            if (!response) {
                return;
            }
            if (!response.ok) {
                if (response.status === 409 || response.status === 404) {
                    const message = await dashboardError(response, "This exception changed.");
                    await loadQueue();
                    notify(message, "error");
                    return;
                }
                throw new Error(await dashboardError(response, "Couldn't resolve this exception."));
            }
            const { exception } = await response.json();
            if (exception?.id !== id || exception.resolution_status !== "RESOLVED" || exception.resolution_action !== action) {
                throw new Error("Unexpected exception resolution response");
            }
            await loadQueue();
            notify("Exception resolved.", "success");
        }, "Couldn't resolve this exception.");
    }

    signIn.addEventListener("submit", (event) => {
        event.preventDefault();
        perform(async () => {
            const credentials = new FormData(signIn);
            signIn.elements.password.value = "";
            const response = await withAuthLock(() => post(dashboard.dataset.loginUrl, {
                body: { email: credentials.get("email"), password: credentials.get("password") },
            }));
            if (!response.ok) {
                throw new Error(await dashboardError(response, "Couldn't sign you in."));
            }
            const data = await response.json();
            saveToken(data);
            changeIdentity(data.user);
            signIn.reset();
            if (usable()) {
                await loadQueue();
            }
        }, "Couldn't sign you in.");
    });

    signOut.addEventListener("click", () => perform(async () => {
        const response = await authenticated(() => post(dashboard.dataset.logoutUrl, { bearer }), { action: true, dispatcherOnly: false });
        if (response && !response.ok) {
            throw new Error("Couldn't sign you out. Try again.");
        }
        if (response) {
            changeIdentity();
            signIn.elements.email.focus();
        }
    }, "Couldn't sign you out."));

    function showPage(requestedPage) {
        if (pending || !usable()) {
            return;
        }
        perform(async () => {
            page = requestedPage;
            await loadQueue();
        }, "Couldn't refresh exceptions.");
    }

    refresh.addEventListener("click", () => showPage(page));
    previous.addEventListener("click", () => showPage(page - 1));
    next.addEventListener("click", () => showPage(page + 1));
    perform(async () => {
        try {
            await withAuthLock(restore);
        } catch {
            changeIdentity();
            throw new Error("Couldn't restore your session. Sign in to continue.");
        }
        if (usable()) {
            await loadQueue();
        }
    }, "Couldn't load the dispatcher dashboard.");
})();