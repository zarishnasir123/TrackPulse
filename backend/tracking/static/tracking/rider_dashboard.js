(() => {
    "use strict";

    const dashboard = document.getElementById("rider-dashboard");
    const signInForm = document.getElementById("rider-sign-in");
    const signInButton = signInForm.querySelector("button");
    const signOutButton = document.getElementById("sign-out");
    const signInFeedback = document.getElementById("sign-in-feedback");
    const sessionFeedback = document.getElementById("session-feedback");
    const connectionStatus = document.getElementById("connection-status");
    const placeholder = document.getElementById("offer-placeholder");
    const placeholderTitle = document.getElementById("offer-placeholder-title");
    const offerPanel = document.getElementById("pending-offer");
    const offerActions = document.getElementById("offer-actions");
    const actionFeedback = document.getElementById("offer-response-feedback");
    const acceptButton = document.getElementById("accept-offer");
    const rejectButton = document.getElementById("reject-offer");
    const rejectionReason = document.getElementById("rejection-reason");
    const countdown = document.getElementById("offer-countdown");
    const deliveryId = document.getElementById("delivery-id");
    const pickupDistance = document.getElementById("pickup-distance");
    const travelDuration = document.getElementById("estimated-travel");
    const deliveryStatus = document.getElementById("delivery-status");
    const distanceFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

    const pollInterval = Number(dashboard.dataset.pollIntervalMs);
    const readTimeout = 10000;
    const offerIdMarker = "00000000-0000-0000-0000-000000000000";
    const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
    const requestOptions = {
        cache: "no-store",
        credentials: "same-origin",
        mode: "same-origin",
        redirect: "error",
    };

    let accessToken;
    let authState = "restoring";
    let authActionPending = false;
    let authQueue = Promise.resolve();
    let pageAway = false;
    let pollTimer;
    let countdownTimer;
    let currentRead;
    let offerWindow;
    let offerAction;
    let resolvedOfferId;

    function setText(element, value) {
        if (element.textContent !== value) {
            element.textContent = value;
        }
    }

    function setFeedback(element, message = "") {
        setText(element, message);
        element.hidden = !message;
    }

    function setActionFeedback(message, tone = "") {
        actionFeedback.dataset.tone = tone;
        setText(actionFeedback, message);
    }

    function updateActionControls() {
        offerActions.disabled = offerPanel.hidden || Boolean(offerAction) || authState !== "ready";
        offerActions.setAttribute("aria-busy", String(Boolean(offerAction)));
        signOutButton.disabled = authActionPending || Boolean(offerAction);
    }

    function setConnection(message, tone = "") {
        setText(connectionStatus, message);
        connectionStatus.dataset.tone = tone;
    }

    function clearOffer(message = "") {
        clearInterval(countdownTimer);
        offerPanel.hidden = true;
        updateActionControls();
        setText(deliveryId, "");
        setText(pickupDistance, "");
        setText(travelDuration, "");
        setText(deliveryStatus, "");
        setText(countdown, "");
        setText(placeholderTitle, message);
        placeholder.hidden = !message;
    }

    function enterAuthState(nextState) {
        authState = nextState;
        signInForm.hidden = nextState !== "signed-out";
        signOutButton.hidden = !["ready", "blocked", "missing-profile"].includes(nextState);
        if (nextState !== "ready") {
            offerWindow = undefined;
            resolvedOfferId = undefined;
            rejectionReason.value = "";
            setActionFeedback("");
            clearOffer();
        }

        if (nextState === "signed-out") {
            accessToken = undefined;
            setConnection("Sign-in required");
        } else if (nextState === "blocked") {
            setConnection("Rider account required");
            setFeedback(sessionFeedback, "Sign out to use a rider account.");
        } else if (nextState === "missing-profile") {
            setConnection("Rider profile required");
            setFeedback(sessionFeedback, "Open the API docs to get your rider profile, then reload this page.");
        } else {
            setConnection("Checking for offers");
        }
    }

    function setAuthPending(pending) {
        authActionPending = pending;
        signInButton.disabled = pending;
        updateActionControls();
        signInForm.setAttribute("aria-busy", String(pending));
    }

    function withAuthLock(action) {
        // A rotating refresh cookie is shared by all dashboard tabs.
        const run = () => navigator.locks
            ? navigator.locks.request("trackpulse-rider-auth", action)
            : action();
        const result = authQueue.then(run, run);
        authQueue = result.catch(() => {});
        return result;
    }

    async function postAuth(url, { body, token } = {}) {
        const csrfResponse = await fetch(dashboard.dataset.csrfUrl, {
            ...requestOptions,
            headers: { Accept: "application/json" },
        });
        if (!csrfResponse.ok) {
            throw new Error("CSRF request failed");
        }
        const csrf = await csrfResponse.json();
        const headers = { Accept: "application/json", "X-CSRFToken": csrf.csrf_token };
        if (body !== undefined) {
            headers["Content-Type"] = "application/json";
        }
        if (token) {
            headers.Authorization = "Bearer " + token;
        }
        return fetch(url, {
            ...requestOptions,
            method: "POST",
            headers,
            body: body === undefined ? undefined : JSON.stringify(body),
        });
    }

    function storeToken(data) {
        if (typeof data.access_token !== "string" || !data.access_token) {
            throw new Error("Invalid token response");
        }
        accessToken = data.access_token;
    }

    async function renewAccess() {
        const response = await postAuth(dashboard.dataset.refreshUrl);
        if (response.status === 401) {
            return false;
        }
        if (!response.ok) {
            throw new Error("Session refresh failed");
        }
        storeToken(await response.json());
        return true;
    }

    async function refreshForPolling(signal) {
        return withAuthLock(async () => {
            if (signal.aborted || authActionPending) {
                return false;
            }
            try {
                if (await renewAccess()) {
                    enterAuthState("ready");
                    return true;
                }
                enterAuthState("signed-out");
            } catch {
                enterAuthState("signed-out");
                setFeedback(signInFeedback, "We couldn't restore your session. Sign in to continue.");
            }
            return false;
        });
    }

    async function getActiveOffer(controller) {
        const startedAt = performance.now();
        const timeout = setTimeout(() => controller.abort("timeout"), readTimeout);
        try {
            const response = await fetch(dashboard.dataset.offerUrl, {
                ...requestOptions,
                headers: {
                    Accept: "application/json",
                    Authorization: "Bearer " + accessToken,
                },
                signal: controller.signal,
            });
            const data = response.ok ? await response.json() : null;
            return { status: response.status, data, startedAt };
        } finally {
            clearTimeout(timeout);
        }
    }

    function formatDuration(seconds) {
        if (!Number.isFinite(seconds) || seconds < 0) {
            return "—";
        }
        const duration = Math.round(seconds);
        const hours = Math.floor(duration / 3600);
        const minutes = Math.floor(duration / 60) % 60;
        if (hours) {
            return hours + " hr " + minutes + " min";
        }
        return minutes ? minutes + " min" : duration + " sec";
    }

    function showActiveOffer(offer, startedAt) {
        if (offer === null) {
            offerWindow = undefined;
            clearOffer("No pending offer");
            setConnection("Listening", "live");
            return;
        }
        if (!offer || offer.status !== "PENDING" || typeof offer.id !== "string" || !uuid.test(offer.id)
            || offer.delivery_id == null || !Number.isFinite(offer.remaining_seconds)) {
            throw new Error("Invalid offer response");
        }
        if (offer.id === resolvedOfferId) {
            clearOffer("No pending offer");
            setConnection("Listening", "live");
            return;
        }
        resolvedOfferId = undefined;
        if (offerWindow?.id !== offer.id) {
            rejectionReason.value = "";
        }

        // The request start keeps network delay from adding time to the visual countdown.
        let deadline = startedAt + Math.max(0, offer.remaining_seconds) * 1000;
        if (offerWindow?.id === offer.id && offerWindow.expiresAt === offer.expires_at) {
            deadline = Math.min(deadline, offerWindow.deadline);
        }
        offerWindow = {
            id: offer.id,
            deliveryId: offer.delivery_id,
            expiresAt: offer.expires_at,
            deadline,
        };

        setText(deliveryId, String(offer.delivery_id));
        const pickup = offer.pickup_distance_km;
        setText(pickupDistance, Number.isFinite(pickup) ? distanceFormatter.format(pickup) + " km" : "—");
        setText(travelDuration, formatDuration(offer.estimated_duration_seconds));
        const status = typeof offer.delivery_status === "string"
            ? offer.delivery_status.replaceAll("_", " ").toLowerCase()
            : "";
        setText(deliveryStatus, status ? status[0].toUpperCase() + status.slice(1) : "—");
        placeholder.hidden = true;
        offerPanel.hidden = false;
        updateActionControls();
        setConnection("Offer received", "live");

        clearInterval(countdownTimer);
        function updateCountdown() {
            const seconds = Math.ceil((deadline - performance.now()) / 1000);
            if (seconds <= 0) {
                clearOffer("Offer expired");
                setConnection("Listening", "live");
                return;
            }
            const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
            const remainder = String(seconds % 60).padStart(2, "0");
            setText(countdown, minutes + ":" + remainder);
        }
        updateCountdown();
        if (!offerPanel.hidden) {
            countdownTimer = setInterval(updateCountdown, 250);
        }
    }

    function canPoll() {
        return !document.hidden && !pageAway && !authActionPending && !offerAction
            && (authState === "ready" || authState === "restoring");
    }

    function queuePoll(delay = pollInterval) {
        clearTimeout(pollTimer);
        if (canPoll() && !currentRead) {
            pollTimer = setTimeout(poll, delay);
        }
    }

    function stopPolling() {
        clearTimeout(pollTimer);
        currentRead?.abort();
    }

    function pause() {
        stopPolling();
        clearOffer();
    }

    async function poll() {
        if (!canPoll() || currentRead) {
            return;
        }

        const controller = new AbortController();
        currentRead = controller;
        try {
            if (authState === "restoring" && !await refreshForPolling(controller.signal)) {
                return;
            }
            if (controller.signal.aborted) {
                return;
            }
            let result = await getActiveOffer(controller);
            if (result.status === 401) {
                clearOffer("Checking for offers");
                if (!await refreshForPolling(controller.signal) || controller.signal.aborted) {
                    return;
                }
                result = await getActiveOffer(controller);
            }
            if (controller.signal.aborted) {
                return;
            }
            if (result.status === 401) {
                enterAuthState("signed-out");
            } else if (result.status === 403) {
                enterAuthState("blocked");
            } else if (result.status === 404) {
                enterAuthState("missing-profile");
            } else if (result.status === 200) {
                showActiveOffer(result.data?.offer, result.startedAt);
            } else {
                throw new Error("Offer request failed");
            }
        } catch {
            if ((!controller.signal.aborted || controller.signal.reason === "timeout") && canPoll()) {
                clearOffer("Offer updates unavailable");
                setConnection("Reconnecting");
            }
        } finally {
            currentRead = undefined;
            queuePoll();
        }
    }

    function resolveOffer(offerId, message, tone) {
        resolvedOfferId = offerId;
        offerWindow = undefined;
        rejectionReason.value = "";
        clearOffer("No pending offer");
        setActionFeedback(message, tone);
    }

    async function sendOfferResponse(url, body) {
        return withAuthLock(async () => {
            let response = await postAuth(url, { token: accessToken, body });
            if (response.status === 401 && await renewAccess()) {
                response = await postAuth(url, { token: accessToken, body });
            }
            return response;
        });
    }

    async function respondToOffer(action) {
        if (offerAction || authActionPending || authState !== "ready" || !offerWindow
            || offerPanel.hidden || document.hidden || pageAway) {
            return;
        }

        const target = offerWindow;
        const reason = action === "reject" ? rejectionReason.value.trim() : "";
        if (reason.length > 255) {
            setActionFeedback("Use 255 characters or fewer for the rejection reason.", "error");
            return;
        }
        const urlTemplate = action === "accept" ? dashboard.dataset.acceptOfferUrl : dashboard.dataset.rejectOfferUrl;
        const url = urlTemplate.replace(offerIdMarker, encodeURIComponent(target.id.toLowerCase()));
        const body = reason ? { reason } : undefined;

        offerAction = action;
        stopPolling();
        updateActionControls();
        setActionFeedback("Sending your response");
        try {
            const response = await sendOfferResponse(url, body);
            if (response.status === 401) {
                enterAuthState("signed-out");
                setFeedback(signInFeedback, "Sign in to check your offer.");
            } else if (response.status === 403) {
                enterAuthState("blocked");
            } else if (response.status === 404 || response.status === 409) {
                resolveOffer(target.id, "The offer for delivery " + target.deliveryId + " is no longer available.", "error");
            } else if (response.status === 400 && action === "reject") {
                setActionFeedback("Check the rejection reason and try again.", "error");
            } else if (response.ok) {
                const data = await response.json();
                const expected = action === "accept" ? "ACCEPTED" : "REJECTED";
                if (data.offer?.id !== target.id || data.offer.status !== expected) {
                    throw new Error("Unexpected offer response");
                }
                const message = action === "accept"
                    ? "Delivery " + target.deliveryId + " assigned to you."
                    : "Offer for delivery " + target.deliveryId + " rejected.";
                resolveOffer(target.id, message, "success");
            } else {
                throw new Error("Offer response failed");
            }
        } catch {
            setActionFeedback("We couldn't confirm your response.", "error");
        } finally {
            offerAction = undefined;
            updateActionControls();
            queuePoll(0);
        }
    }

    acceptButton.addEventListener("click", () => respondToOffer("accept"));
    rejectButton.addEventListener("click", () => respondToOffer("reject"));

    signInForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (authActionPending) {
            return;
        }
        setAuthPending(true);
        setFeedback(signInFeedback);
        setFeedback(sessionFeedback);
        const form = new FormData(signInForm);
        signInForm.elements.password.value = "";
        try {
            await withAuthLock(async () => {
                const response = await postAuth(dashboard.dataset.loginUrl, {
                    body: { email: form.get("email"), password: form.get("password") },
                });
                if (response.status === 401) {
                    setFeedback(signInFeedback, "Invalid email or password.");
                    return;
                }
                if (response.status === 429) {
                    setFeedback(signInFeedback, "Too many sign-in attempts. Try again in a minute.");
                    return;
                }
                if (!response.ok) {
                    throw new Error("Sign-in request failed");
                }
                const data = await response.json();
                storeToken(data);
                signInForm.reset();
                enterAuthState(data.user?.role === "RIDER" ? "ready" : "blocked");
            });
        } catch {
            setFeedback(signInFeedback, "We couldn't sign you in. Try again.");
        } finally {
            setAuthPending(false);
            queuePoll(0);
        }
    });

    signOutButton.addEventListener("click", async () => {
        if (authActionPending || offerAction) {
            return;
        }
        setAuthPending(true);
        setFeedback(sessionFeedback);
        pause();
        setConnection("Signing out");
        try {
            await withAuthLock(async () => {
                let response = await postAuth(dashboard.dataset.logoutUrl, { token: accessToken });
                if (response.status === 401) {
                    if (!await renewAccess()) {
                        enterAuthState("signed-out");
                        return;
                    }
                    response = await postAuth(dashboard.dataset.logoutUrl, { token: accessToken });
                }
                if (!response.ok) {
                    throw new Error("Sign-out request failed");
                }
                enterAuthState("signed-out");
            });
            signInForm.elements.email.focus();
        } catch {
            enterAuthState(authState);
            setFeedback(sessionFeedback, "We couldn't sign you out. Try again.");
        } finally {
            setAuthPending(false);
            queuePoll(0);
        }
    });

    document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
            pause();
            if (!authActionPending && authState === "ready") {
                setConnection("Updates paused");
            }
        } else {
            queuePoll(0);
        }
    });

    window.addEventListener("pagehide", () => {
        pageAway = true;
        pause();
    });
    window.addEventListener("pageshow", () => {
        pageAway = false;
        queuePoll(0);
    });

    queuePoll(0);
})();
