(() => {
    "use strict";

    const dashboard = document.getElementById("customer-dashboard");
    const signIn = document.getElementById("customer-sign-in");
    const signInButton = signIn.querySelector("button");
    const signOut = document.getElementById("customer-sign-out");
    const connection = document.getElementById("customer-connection");
    const feedback = document.getElementById("customer-feedback");
    const deliverySection = document.getElementById("customer-deliveries");
    const ordersList = document.getElementById("customer-orders");
    const empty = document.getElementById("customer-empty");
    const pagination = document.getElementById("customer-pagination");
    const previousPage = document.getElementById("customer-previous-page");
    const nextPage = document.getElementById("customer-next-page");
    const pageNumber = document.getElementById("customer-page-number");
    const verification = document.getElementById("customer-verification");
    const verificationHeading = document.getElementById("customer-verification-heading");
    const verificationCode = document.getElementById("customer-verification-code");
    const verificationExpiry = document.getElementById("customer-verification-expiry");
    const livePanel = document.getElementById("customer-live");
    const liveHeading = document.getElementById("customer-live-heading");
    const liveState = document.getElementById("customer-live-state");
    const liveStatus = document.getElementById("customer-live-status");
    const livePosition = document.getElementById("customer-live-position");
    const liveTime = document.getElementById("customer-live-time");
    const liveStop = document.getElementById("customer-live-stop");

    const { dashboardRequests, dashboardError } = window.trackPulseDashboard;
    const { post, read, withAuthLock } = dashboardRequests(dashboard.dataset.csrfUrl);
    const { connectLive } = window.trackPulseLive;
    const pollInterval = 5000;
    const pageSize = 20;
    const finishedStatuses = new Set(["DELIVERED", "CANCELLED", "RETURNED"]);
    const liveStates = {
        connecting: "Connecting", live: "Live", reconnecting: "Reconnecting",
        ended: "Delivery finished", refused: "Tracking not available",
    };
    let accessToken;
    let customerId;
    let state = "restoring";
    let actionPending = false;
    let pageAway = false;
    let currentRead;
    let pollTimer;
    let expiryTimer;
    let code;
    let page = 1;
    let totalPages = 1;
    let renderedOrders;
    let orderButtons = [];
    let live;

    function readable(status) {
        const text = status.replaceAll("_", " ").toLowerCase();
        return text[0].toUpperCase() + text.slice(1);
    }

    function setText(element, text) {
        if (element.textContent !== text) {
            element.textContent = text;
        }
    }

    function setFeedback(text = "", tone = "") {
        feedback.dataset.tone = tone;
        setText(feedback, text);
    }

    function setStatus(text, tone = "") {
        connection.dataset.tone = tone;
        setText(connection, text);
    }

    function updateControls() {
        signInButton.disabled = actionPending;
        signOut.disabled = actionPending;
        previousPage.disabled = actionPending || page <= 1;
        nextPage.disabled = actionPending || page >= totalPages;
        for (const { button, deliveryId, action } of orderButtons) {
            button.disabled = actionPending;
            if (action === "generate") {
                setText(button, code?.deliveryId === deliveryId ? "Regenerate code" : "Generate code");
            }
        }
    }

    function clearCode() {
        clearTimeout(expiryTimer);
        code = undefined;
        verification.hidden = true;
        setText(verificationHeading, "");
        setText(verificationCode, "");
        verificationExpiry.removeAttribute("datetime");
        setText(verificationExpiry, "");
        updateControls();
    }

    function clearOrders() {
        page = 1;
        totalPages = 1;
        renderedOrders = undefined;
        orderButtons = [];
        ordersList.replaceChildren();
        empty.hidden = true;
        pagination.hidden = true;
        clearCode();
        stopLive();
    }

    function applyIdentity(user) {
        if (!Number.isSafeInteger(user?.id)) {
            throw new Error("Invalid account response");
        }
        if (user.id !== customerId) {
            clearOrders();
            setFeedback();
        }
        customerId = user.id;
        state = user.role === "CUSTOMER" ? "ready" : "blocked";
        signIn.hidden = true;
        signOut.hidden = false;
        deliverySection.hidden = state !== "ready";
        if (state === "blocked") {
            clearOrders();
            setStatus("Customer account required");
            setFeedback("Sign out to use a customer account.");
        } else {
            setStatus("Checking deliveries");
        }
    }

    function signedOut(message = "") {
        accessToken = undefined;
        customerId = undefined;
        state = "signed-out";
        deliverySection.hidden = true;
        signOut.hidden = true;
        signIn.hidden = false;
        clearOrders();
        setStatus("Sign-in required");
        setFeedback(message, message ? "error" : "");
    }

    function saveToken(payload) {
        if (typeof payload.access_token !== "string" || !payload.access_token) {
            throw new Error("Invalid token response");
        }
        accessToken = payload.access_token;
    }

    async function renewSession() {
        const response = await post(dashboard.dataset.refreshUrl);
        if (response.status === 401) {
            signedOut();
            return false;
        }
        if (!response.ok) {
            throw new Error("Session refresh failed");
        }
        saveToken(await response.json());
        const identity = await read(dashboard.dataset.meUrl, undefined, accessToken);
        if (identity.status === 401) {
            signedOut();
            return false;
        }
        if (!identity.ok) {
            throw new Error("Account lookup failed");
        }
        applyIdentity((await identity.json()).user);
        return true;
    }

    function canPoll() {
        return !document.hidden && !pageAway && !actionPending
            && (state === "ready" || state === "restoring");
    }

    function stopPolling() {
        clearTimeout(pollTimer);
        currentRead?.abort();
    }

    function queuePoll(delay = pollInterval) {
        clearTimeout(pollTimer);
        if (canPoll() && !currentRead) {
            pollTimer = setTimeout(poll, delay);
        }
    }

    function showOrders(data) {
        if (!Array.isArray(data.results) || !Number.isInteger(data.count) || data.count < 0) {
            throw new Error("Invalid delivery list response");
        }
        const orders = data.results.filter((order) => Number.isSafeInteger(order?.delivery?.id)
            && order.delivery.id > 0 && typeof order.delivery.status === "string");
        const snapshot = orders.map(({ delivery, dropoff_address }) =>
            [delivery.id, delivery.status, delivery.can_cancel === true, dropoff_address]);
        const orderListId = JSON.stringify(snapshot);
        if (orderListId !== renderedOrders) {
            renderedOrders = orderListId;
            orderButtons = [];
            const rows = snapshot.map(([deliveryId, status, canCancel, address]) => {
                const panel = document.createElement("article");
                panel.className = "panel";
                const title = document.createElement("h3");
                setText(title, "Delivery #" + deliveryId);
                const location = document.createElement("p");
                location.className = "metric-label";
                setText(location, typeof address === "string" ? address : "");
                const statusLabel = document.createElement("p");
                setText(statusLabel, readable(status));
                panel.append(title, location, statusLabel);
                if (!finishedStatuses.has(status)) {
                    const actions = document.createElement("div");
                    actions.className = "offer-buttons customer-order-actions";
                    actions.append(orderButton(deliveryId, "track", "Track live", trackDelivery));
                    if (canCancel) {
                        actions.append(orderButton(deliveryId, "cancel", "Cancel delivery", cancelDelivery));
                    }
                    if (status === "ARRIVED_AT_DROPOFF") {
                        actions.append(orderButton(deliveryId, "generate", "Generate code", generateCode));
                    }
                    panel.append(actions);
                }
                return panel;
            });
            ordersList.replaceChildren(...rows);
        }

        if (code && !snapshot.some(([deliveryId, status]) =>
            deliveryId === code.deliveryId && status === "ARRIVED_AT_DROPOFF")) {
            clearCode();
        }
        totalPages = Math.max(1, Math.ceil(data.count / pageSize));
        empty.hidden = snapshot.length > 0;
        pagination.hidden = totalPages === 1;
        setText(pageNumber, "Page " + page + " of " + totalPages);
        updateControls();
        setStatus("Deliveries up to date", "live");
    }

    function orderButton(deliveryId, action, label, handler) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "button " + (action === "generate" ? "button-primary" : "button-secondary");
        button.textContent = label;
        button.addEventListener("click", () => handler(deliveryId));
        orderButtons.push({ deliveryId, action, button });
        return button;
    }

    function ordersUrl() {
        const url = new URL(dashboard.dataset.ordersUrl, window.location.origin);
        url.searchParams.set("page", String(page));
        url.searchParams.set("page_size", String(pageSize));
        return url;
    }

    async function poll() {
        if (!canPoll() || currentRead) {
            return;
        }
        const controller = new AbortController();
        currentRead = controller;
        let pollDelay = pollInterval;
        try {
            if (state === "restoring") {
                await withAuthLock(renewSession);
            }
            if (state !== "ready" || controller.signal.aborted) {
                return;
            }

            let response = await read(ordersUrl(), controller.signal, accessToken);
            if (response.status === 401 && !controller.signal.aborted) {
                clearCode();
                const renewed = await withAuthLock(renewSession);
                if (!renewed || state !== "ready" || controller.signal.aborted) {
                    return;
                }
                response = await read(ordersUrl(), controller.signal, accessToken);
            }
            if (controller.signal.aborted) {
                return;
            }
            if (response.status === 401) {
                signedOut();
            } else if (response.status === 403) {
                clearOrders();
                deliverySection.hidden = true;
                state = "blocked";
                setStatus("Customer account required");
            } else if (response.status === 400 && page > 1) {
                page = 1;
                pollDelay = 0;
            } else if (response.ok) {
                const data = await response.json();
                if (!controller.signal.aborted) {
                    showOrders(data);
                }
            } else {
                throw new Error("Delivery list failed");
            }
        } catch {
            if (!controller.signal.aborted) {
                if (state === "restoring") {
                    signedOut("We couldn't restore your session. Sign in to continue.");
                } else {
                    setStatus("Delivery updates unavailable");
                }
            }
        } finally {
            currentRead = undefined;
            queuePoll(pollDelay);
        }
    }

    function expireCode() {
        if (!code) {
            return;
        }
        const remaining = code.deadline - performance.now();
        if (remaining > 0) {
            clearTimeout(expiryTimer);
            expiryTimer = setTimeout(expireCode, Math.ceil(remaining));
            return;
        }
        clearCode();
        setFeedback("The delivery code expired. Generate a new code.");
    }

    function showCode(deliveryId, record, response, startedAt) {
        const expiresAt = Date.parse(record?.expires_at);
        if (!/^[0-9]{6}$/.test(record?.otp ?? "") || typeof record.otp !== "string" || !Number.isFinite(expiresAt)) {
            throw new Error("Invalid verification response");
        }
        const serverNow = Date.parse(response.headers.get("Date"));
        const usableTime = expiresAt - (Number.isFinite(serverNow) ? serverNow : Date.now());
        const deadline = startedAt + usableTime;
        const remaining = deadline - performance.now();
        if (remaining <= 0) {
            setFeedback("The delivery code expired. Generate a new code.", "error");
            return;
        }

        code = { deliveryId, deadline };
        setText(verificationHeading, "Code for delivery #" + deliveryId);
        setText(verificationCode, record.otp);
        verificationExpiry.dateTime = new Date(expiresAt).toISOString();
        setText(verificationExpiry, new Date(expiresAt).toLocaleTimeString(undefined, {
            hour: "numeric", minute: "2-digit", timeZoneName: "short",
        }));
        verification.hidden = false;
        setFeedback("Delivery code ready.", "success");
        expiryTimer = setTimeout(expireCode, Math.ceil(remaining));
        if (!document.hidden) {
            verificationHeading.focus();
        }
    }

    async function requestDeliveryAction(url, owner) {
        const send = () => post(url, { bearer: accessToken });
        let response = await send();
        if (response.status === 401 && await renewSession()) {
            if (customerId !== owner || state !== "ready") {
                return null;
            }
            response = await send();
        }
        return response;
    }

    async function generateCode(deliveryId) {
        if (!canAct(deliveryId, "generate")) {
            return;
        }
        actionPending = true;
        stopPolling();
        clearCode();
        setFeedback("Generating delivery code");
        const owner = customerId;
        const startedAt = performance.now();
        try {
            const url = dashboard.dataset.verificationUrl.replace("/0/", "/" + deliveryId + "/");
            const response = await withAuthLock(() => requestDeliveryAction(url, owner));
            if (!response || owner !== customerId || pageAway) {
                return;
            }
            if (response.status === 401) {
                signedOut("Sign in to generate a delivery code.");
            } else if (response.ok) {
                const { verification: record } = await response.json();
                if (!pageAway && owner === customerId && state === "ready") {
                    showCode(deliveryId, record, response, startedAt);
                }
            } else {
                const { error } = await response.json().catch(() => ({}));
                const message = response.status === 429
                    ? "Too many requests to generate a code. Wait a moment and try again."
                    : "Couldn't generate a code for this delivery.";
                setFeedback(typeof error?.message === "string" ? error.message : message, "error");
            }
        } catch {
            setFeedback("Couldn't generate a delivery code. Try again.", "error");
        } finally {
            actionPending = false;
            updateControls();
            queuePoll(0);
        }
    }

    function stopLive() {
        const previous = live;
        live = undefined;
        previous?.connection.stop();
        livePanel.hidden = true;
    }

    function trackDelivery(deliveryId) {
        if (!canAct(deliveryId, "track")) {
            return;
        }
        stopLive();
        setText(liveHeading, "Live tracking of delivery #" + deliveryId);
        setText(liveStatus, "");
        showPosition(null);
        livePanel.hidden = false;
        liveHeading.focus();

        const owner = customerId;
        const url = dashboard.dataset.liveTicketUrl.replace("/0/", "/" + deliveryId + "/");
        const current = { sequence: 0 };
        live = current;
        current.connection = connectLive({
            async requestTicket() {
                const response = await withAuthLock(() => requestDeliveryAction(url, owner));
                if (!response || [401, 403, 404, 409].includes(response.status)) {
                    return null;
                }
                if (!response.ok) {
                    throw new Error("Ticket request failed");
                }
                return response.json();
            },
            onMessage(message) {
                if (live === current) {
                    showLive(message);
                }
            },
            onState(state) {
                if (live === current) {
                    liveState.dataset.tone = state === "live" ? "live" : "";
                    setText(liveState, liveStates[state] ?? "");
                }
            },
        });
    }

    function showLive(message) {
        if (message.status) {
            setText(liveStatus, readable(message.status));
        }
        if (message.type === "tracking.ended") {
            live.connection.stop("ended");
            showPosition(null);
            return;
        }
        const position = message.type === "location.update" ? message : message.location;
        if (position === null) {
            showPosition(null);
        } else if (position.sequence >= live.sequence) {
            // Updates can overtake each other on the way. Only a newer position may replace the current one.
            live.sequence = position.sequence;
            showPosition(position);
        }
    }

    function showPosition(position) {
        if (!position) {
            setText(livePosition, "Not available");
            setText(liveTime, "");
            return;
        }
        const time = new Date(position.recorded_at).toLocaleTimeString();
        setText(livePosition, position.latitude.toFixed(5) + ", " + position.longitude.toFixed(5));
        setText(liveTime, position.is_stale ? "Signal lost since " + time : time);
    }

    function canAct(deliveryId, action) {
        return state === "ready" && !actionPending && !document.hidden && !pageAway
            && orderButtons.some((control) => control.deliveryId === deliveryId && control.action === action);
    }

    async function cancelDelivery(deliveryId) {
        if (!canAct(deliveryId, "cancel") || !window.confirm("Cancel delivery #" + deliveryId + "?")) {
            return;
        }
        actionPending = true;
        stopPolling();
        updateControls();
        setFeedback("Cancelling delivery");
        const owner = customerId;
        const url = dashboard.dataset.cancelUrl.replace("/0/", "/" + deliveryId + "/");
        try {
            const response = await withAuthLock(() => requestDeliveryAction(url, owner));
            if (!response || owner !== customerId || pageAway) {
                return;
            }
            if (response.status === 401) {
                signedOut("Sign in to manage your deliveries.");
            } else if (response.ok) {
                const { delivery } = await response.json();
                if (delivery?.id !== deliveryId || delivery.status !== "CANCELLED") {
                    throw new Error("Unexpected cancellation response");
                }
                setFeedback("Delivery #" + deliveryId + " cancelled.", "success");
            } else {
                setFeedback(await dashboardError(response, "Couldn't cancel this delivery."), "error");
            }
        } catch {
            setFeedback("Couldn't confirm the cancellation. Refresh your deliveries before retrying.", "error");
        } finally {
            actionPending = false;
            updateControls();
            queuePoll(0);
        }
    }

    signIn.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (actionPending) {
            return;
        }
        actionPending = true;
        updateControls();
        setFeedback();
        const form = new FormData(signIn);
        signIn.elements.password.value = "";
        try {
            const response = await withAuthLock(() => post(dashboard.dataset.loginUrl, {
                body: { email: form.get("email"), password: form.get("password") },
            }));
            if (response.ok) {
                const data = await response.json();
                saveToken(data);
                applyIdentity(data.user);
                signIn.reset();
            } else {
                const message = response.status === 401 ? "Invalid email or password."
                    : response.status === 429 ? "Too many sign-in attempts. Try again in a minute."
                        : "Couldn't sign you in. Try again.";
                setFeedback(message, "error");
            }
        } catch {
            setFeedback("Couldn't sign you in. Try again.", "error");
        } finally {
            actionPending = false;
            updateControls();
            queuePoll(0);
        }
    });

    signOut.addEventListener("click", async () => {
        if (actionPending) {
            return;
        }
        actionPending = true;
        stopPolling();
        clearCode();
        setFeedback();
        setStatus("Signing out");
        const owner = customerId;
        try {
            await withAuthLock(async () => {
                const send = () => post(dashboard.dataset.logoutUrl, { bearer: accessToken });
                let response = await send();
                if (response.status === 401) {
                    if (!await renewSession() || customerId !== owner) {
                        return;
                    }
                    response = await send();
                }
                if (!response.ok) {
                    throw new Error("Sign-out request failed");
                }
                signedOut();
                signIn.elements.email.focus();
            });
        } catch {
            setStatus("Sign-out unavailable");
            setFeedback("Couldn't sign you out. Try again.", "error");
        } finally {
            actionPending = false;
            updateControls();
            queuePoll(0);
        }
    });

    function changePage(offset) {
        const requested = page + offset;
        if (!actionPending && requested >= 1 && requested <= totalPages) {
            stopPolling();
            clearCode();
            page = requested;
            updateControls();
            queuePoll(0);
        }
    }

    liveStop.addEventListener("click", stopLive);
    previousPage.addEventListener("click", () => changePage(-1));
    nextPage.addEventListener("click", () => changePage(1));
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
            stopPolling();
        } else {
            expireCode();
            queuePoll(0);
        }
    });
    window.addEventListener("pagehide", () => {
        pageAway = true;
        stopPolling();
        clearCode();
    });
    window.addEventListener("pageshow", () => {
        pageAway = false;
        queuePoll(0);
    });

    queuePoll(0);
})();
