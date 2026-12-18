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
    const deliveryPanel = document.getElementById("active-delivery");
    const activeDeliveryId = document.getElementById("active-delivery-id");
    const activeStatus = document.getElementById("active-delivery-status");
    const pickupAddress = document.getElementById("active-pickup-address");
    const dropoffAddress = document.getElementById("active-dropoff-address");
    const instructionsRow = document.getElementById("active-instructions-row");
    const instructions = document.getElementById("active-instructions");
    const deliveryActions = document.getElementById("delivery-execution-actions");
    const deliveryButtons = Array.from(deliveryActions.querySelectorAll("button"));
    const deliveryFeedback = document.getElementById("delivery-execution-feedback");
    const actionRequirement = document.getElementById("delivery-action-requirement");
    const completeForm = document.getElementById("complete-delivery-form");
    const deliveryCode = document.getElementById("delivery-otp");
    const completeButton = completeForm.querySelector("button");
    const exceptionForm = document.getElementById("report-exception-form");
    const exceptionButton = exceptionForm.querySelector("button");
    const returnForm = document.getElementById("confirm-return-form");
    const returnButton = returnForm.querySelector("button");
    const executionForms = [completeForm, exceptionForm, returnForm];
    const locationActions = new Set(["arrive-pickup", "arrive-dropoff", "complete", "confirm-return"]);
    const requirementsByStatus = {
        EN_ROUTE_TO_PICKUP: "GPS verification is required to confirm pickup arrival.",
        IN_TRANSIT: "GPS verification is required to confirm drop-off arrival.",
        ARRIVED_AT_DROPOFF: "Proof of delivery is required to complete this delivery.",
        DELIVERY_EXCEPTION: "Wait for the dispatcher to resolve the reported problem.",
        RETURN_REQUIRED: "Return the parcel to the original pickup location.",
        RETURNING: "GPS verification and handover confirmation are required to finish the return.",
    };
    const distanceFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

    const pollInterval = Number(dashboard.dataset.pollIntervalMs);
    const readTimeout = 10000;
    const offerIdMarker = "00000000-0000-0000-0000-000000000000";
    const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
    const { dashboardRequests } = window.trackPulseDashboard;
    const { post, read, withAuthLock } = dashboardRequests(dashboard.dataset.csrfUrl);

    let accessToken;
    let currentUser;
    let authState = "restoring";
    let authActionPending = false;
    let pageAway = false;
    let pollTimer;
    let countdownTimer;
    let currentRead;
    let offerWindow;
    let offerAction;
    let resolvedOfferId;
    let activeDelivery;
    let deliveryActionPending = false;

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

    function setDeliveryFeedback(message, tone = "") {
        deliveryFeedback.dataset.tone = tone;
        setText(deliveryFeedback, message);
    }

    function updateActionControls() {
        const unavailable = authState !== "ready" || authActionPending || offerAction || deliveryActionPending;
        offerActions.disabled = offerPanel.hidden || Boolean(unavailable);
        offerActions.setAttribute("aria-busy", String(Boolean(offerAction)));
        deliveryActions.disabled = deliveryPanel.hidden || Boolean(unavailable);
        deliveryActions.setAttribute("aria-busy", String(deliveryActionPending));
        signOutButton.disabled = authActionPending || Boolean(offerAction) || deliveryActionPending;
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

    function clearDelivery() {
        activeDelivery = undefined;
        deliveryPanel.hidden = true;
        deliveryActions.hidden = true;
        for (const form of executionForms) {
            form.hidden = true;
            form.reset();
        }
        setText(activeDeliveryId, "");
        setText(activeStatus, "");
        setText(pickupAddress, "");
        setText(dropoffAddress, "");
        setText(instructions, "");
        instructionsRow.hidden = true;
        setText(actionRequirement, "");
        actionRequirement.hidden = true;
        for (const button of deliveryButtons) {
            button.hidden = true;
        }
        updateActionControls();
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
            setDeliveryFeedback("");
            clearDelivery();
            clearOffer();
        }

        if (nextState === "signed-out") {
            accessToken = undefined;
            currentUser = undefined;
            setConnection("Sign-in required");
        } else if (nextState === "blocked") {
            setConnection("Rider account required");
            setFeedback(sessionFeedback, "Sign out to use a rider account.");
        } else if (nextState === "missing-profile") {
            setConnection("Rider profile required");
            setFeedback(sessionFeedback, "Open the API docs to get your rider profile, then reload this page.");
        } else {
            setConnection("Checking assignments");
        }
    }

    function setAuthPending(pending) {
        authActionPending = pending;
        signInButton.disabled = pending;
        updateActionControls();
        signInForm.setAttribute("aria-busy", String(pending));
    }

    function storeToken(data) {
        if (typeof data.access_token !== "string" || !data.access_token) {
            throw new Error("Invalid token response");
        }
        accessToken = data.access_token;
    }

    async function renewAccess() {
        const response = await post(dashboard.dataset.refreshUrl);
        if (response.status === 401) {
            return false;
        }
        if (!response.ok) {
            throw new Error("Session refresh failed");
        }
        storeToken(await response.json());
        const identity = await read(dashboard.dataset.meUrl, undefined, accessToken);
        if (identity.status === 401) {
            return false;
        }
        if (!identity.ok) {
            throw new Error("Account lookup failed");
        }
        const { user } = await identity.json();
        if (!Number.isSafeInteger(user?.id) || (currentUser && currentUser.id !== user.id)) {
            return false;
        }
        currentUser = user;
        return true;
    }

    async function refreshForPolling(signal) {
        return withAuthLock(async () => {
            if (signal.aborted || authActionPending) {
                return false;
            }
            try {
                if (await renewAccess()) {
                    enterAuthState(currentUser.role === "RIDER" ? "ready" : "blocked");
                    return authState === "ready";
                }
                enterAuthState("signed-out");
            } catch {
                enterAuthState("signed-out");
                setFeedback(signInFeedback, "We couldn't restore your session. Sign in to continue.");
            }
            return false;
        });
    }

    async function readDashboardResource(url, controller) {
        const startedAt = performance.now();
        const timeout = setTimeout(() => controller.abort("timeout"), readTimeout);
        try {
            const response = await read(url, controller.signal, accessToken);
            const data = response.ok ? await response.json() : null;
            return { status: response.status, data, startedAt };
        } finally {
            clearTimeout(timeout);
        }
    }

    async function readDashboard(controller) {
        const delivery = await readDashboardResource(dashboard.dataset.activeDeliveryUrl, controller);
        if (delivery.status !== 200 || delivery.data?.delivery !== null) {
            return { ...delivery, resource: "delivery" };
        }
        const offer = await readDashboardResource(dashboard.dataset.offerUrl, controller);
        return { ...offer, resource: "offer" };
    }

    function formatStatus(status) {
        const readable = typeof status === "string" ? status.replaceAll("_", " ").toLowerCase() : "";
        return readable ? readable[0].toUpperCase() + readable.slice(1) : "";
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

    function showActiveDelivery(delivery) {
        if (!Number.isSafeInteger(delivery?.id) || delivery.id < 1 || typeof delivery.status !== "string"
            || !Array.isArray(delivery.available_actions)) {
            throw new Error("Invalid active delivery response");
        }

        if (activeDelivery?.id !== delivery.id || activeDelivery?.status !== delivery.status) {
            for (const form of executionForms) {
                form.reset();
            }
        }
        activeDelivery = delivery;
        offerWindow = undefined;
        clearOffer();
        setText(activeDeliveryId, "#" + delivery.id);
        setText(activeStatus, formatStatus(delivery.status));
        setText(pickupAddress, delivery.pickup_address || "");
        setText(dropoffAddress, delivery.dropoff_address || "");
        setText(instructions, delivery.delivery_instructions || "");
        instructionsRow.hidden = !delivery.delivery_instructions;

        for (const button of deliveryButtons) {
            button.hidden = !delivery.available_actions.includes(button.dataset.action);
        }
        deliveryActions.hidden = deliveryButtons.every((button) => button.hidden);
        completeForm.hidden = completeButton.hidden;
        exceptionForm.hidden = exceptionButton.hidden;
        returnForm.hidden = returnButton.hidden;
        const requirement = requirementsByStatus[delivery.status];
        setText(actionRequirement, requirement || "");
        actionRequirement.hidden = !requirement;
        deliveryPanel.hidden = false;
        updateActionControls();
        setConnection("Delivery active", "live");
    }

    function showActiveOffer(offer, startedAt) {
        clearDelivery();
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
        setText(deliveryStatus, formatStatus(offer.delivery_status) || "\u2014");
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
        return !document.hidden && !pageAway && !authActionPending && !offerAction && !deliveryActionPending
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
        clearDelivery();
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
            let result = await readDashboard(controller);
            if (result.status === 401) {
                clearDelivery();
                clearOffer("Checking assignments");
                if (!await refreshForPolling(controller.signal) || controller.signal.aborted) {
                    return;
                }
                result = await readDashboard(controller);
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
                if (result.resource === "delivery") {
                    showActiveDelivery(result.data?.delivery);
                } else {
                    showActiveOffer(result.data?.offer, result.startedAt);
                }
            } else {
                throw new Error("Dashboard request failed");
            }
        } catch {
            if ((!controller.signal.aborted || controller.signal.reason === "timeout") && canPoll()) {
                clearDelivery();
                clearOffer("Updates unavailable");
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

    async function authenticatedPost(url, body) {
        return withAuthLock(async () => {
            let response = await post(url, { bearer: accessToken, body });
            if (response.status === 401 && await renewAccess() && currentUser.role === "RIDER") {
                response = await post(url, { bearer: accessToken, body });
            }
            return response;
        });
    }

    async function respondToOffer(action) {
        if (offerAction || deliveryActionPending || authActionPending || authState !== "ready" || !offerWindow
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
            const response = await authenticatedPost(url, body);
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

    class LocationUnavailable extends Error {}

    function currentLocation() {
        if (!navigator.geolocation) {
            return Promise.reject(new LocationUnavailable("Enable location access in a secure browser to continue."));
        }
        return new Promise((resolve, reject) => {
            navigator.geolocation.getCurrentPosition(
                (position) => {
                    const { latitude, longitude, accuracy } = position.coords;
                    const observedAt = new Date(position.timestamp);
                    if (!Number.isFinite(latitude) || Math.abs(latitude) > 90 || !Number.isFinite(longitude)
                        || Math.abs(longitude) > 180 || !Number.isFinite(accuracy) || accuracy < 0
                        || !Number.isFinite(observedAt.getTime())) {
                        reject(new LocationUnavailable("Your device returned an invalid location. Try again."));
                        return;
                    }
                    resolve({
                        latitude: latitude.toFixed(6),
                        longitude: longitude.toFixed(6),
                        recorded_at: observedAt.toISOString(),
                        accuracy_meters: accuracy,
                    });
                },
                (error) => {
                    const messages = {
                        1: "Location access was denied. Allow it in your browser and try again.",
                        2: "Your location is unavailable. Check that device location is enabled and try again.",
                        3: "Couldn't get a location in time. Try again where GPS reception is stronger.",
                    };
                    reject(new LocationUnavailable(messages[error.code] || "Couldn't get your location. Try again."));
                },
                { enableHighAccuracy: true, maximumAge: 0, timeout: 10000 },
            );
        });
    }

    async function readActionError(response) {
        const data = await response.json().catch(() => ({}));
        return data?.error;
    }

    function actionErrorMessage(error, fallback) {
        const message = typeof error?.message === "string" ? error.message : fallback;
        const remainingAttempts = error?.fields?.remaining_attempts?.[0];
        if (error?.code === "invalid_otp" && /^[0-9]+$/.test(remainingAttempts ?? "")) {
            return message + " Attempts remaining: " + remainingAttempts + ".";
        }
        if (error?.code === "validation_error") {
            const fieldError = Object.values(error.fields || {}).flat()
                .find((detail) => typeof detail === "string");
            return fieldError || message;
        }
        return message;
    }

    function deliverySignInRequired() {
        enterAuthState("signed-out");
        setFeedback(signInFeedback, "Sign in to continue your delivery.");
    }

    async function deliveredMessage(deliveryId) {
        const message = "Delivery #" + deliveryId + " confirmed delivered.";
        try {
            const result = await readDashboardResource(dashboard.dataset.profileUrl, new AbortController());
            const availability = formatStatus(result.data?.rider?.availability_status);
            return availability ? message + " Rider availability: " + availability + "." : message;
        } catch {
            return message;
        }
    }

    async function advanceDelivery(button) {
        if (deliveryActionPending || offerAction || authActionPending || authState !== "ready"
            || deliveryPanel.hidden || document.hidden || pageAway
            || !activeDelivery?.available_actions.includes(button.dataset.action)) {
            return;
        }

        const action = button.dataset.action;
        let body;
        if (action === "complete") {
            const otp = deliveryCode.value;
            if (!/^[0-9]{6}$/.test(otp)) {
                setDeliveryFeedback("Enter the customer's six-digit code.", "error");
                return;
            }
            body = { otp };
            deliveryCode.value = "";
        } else if (action === "report-exception") {
            const fields = new FormData(exceptionForm);
            const reasonCode = fields.get("reason_code");
            if (!reasonCode) {
                setDeliveryFeedback("Choose a reason for the delivery problem.", "error");
                return;
            }
            body = { reason_code: reasonCode, description: fields.get("description").trim() };
        } else if (action === "confirm-return") {
            if (!returnForm.elements.handover_confirmed.checked) {
                setDeliveryFeedback("Confirm the parcel handover before completing the return.", "error");
                return;
            }
            body = { handover_confirmed: true };
        }

        const deliveryId = activeDelivery.id;
        const url = button.dataset.url.replace(/\/0\/(?=[^/]+\/$)/, "/" + deliveryId + "/");
        deliveryActionPending = true;
        stopPolling();
        updateActionControls();
        setDeliveryFeedback("Updating delivery");

        try {
            if (locationActions.has(action)) {
                setDeliveryFeedback("Checking your location");
                const position = await currentLocation();
                if (document.hidden || pageAway) {
                    setDeliveryFeedback("");
                    return;
                }
                const saved = await authenticatedPost(dashboard.dataset.locationUrl, position);
                if (saved.status === 401) {
                    deliverySignInRequired();
                    return;
                }
                if (!saved.ok) {
                    const error = await readActionError(saved);
                    // A repeated fix cannot replace stored GPS. The action still checks the stored fix.
                    if (saved.status !== 409 || error?.code !== "stale_location") {
                        setDeliveryFeedback(actionErrorMessage(error, "Couldn't send your location. Try again."), "error");
                        return;
                    }
                }
                if (document.hidden || pageAway) {
                    setDeliveryFeedback("");
                    return;
                }
                setDeliveryFeedback("Updating delivery");
            }

            const response = await authenticatedPost(url, body);
            if (response.status === 401) {
                deliverySignInRequired();
            } else if (!response.ok) {
                if (response.status === 404 || response.status === 409) {
                    clearDelivery();
                }
                const fallback = response.status === 429
                    ? "Too many attempts. Wait a moment before trying again."
                    : "We couldn't complete the delivery action.";
                setDeliveryFeedback(actionErrorMessage(await readActionError(response), fallback), "error");
            } else {
                const { delivery } = await response.json();
                if (delivery !== null && delivery?.id !== deliveryId) {
                    throw new Error("Unexpected delivery response");
                }
                if (delivery?.status === "DELIVERED") {
                    clearDelivery();
                    setDeliveryFeedback(await deliveredMessage(deliveryId), "success");
                } else if (delivery?.status === "RETURNED") {
                    clearDelivery();
                    setDeliveryFeedback("Delivery #" + deliveryId + " confirmed returned.", "success");
                } else {
                    if (delivery === null) {
                        clearDelivery();
                    } else if (!document.hidden && !pageAway) {
                        showActiveDelivery(delivery);
                    }
                    const updatedStatus = delivery ? " to " + formatStatus(delivery.status) : "";
                    setDeliveryFeedback("Delivery #" + deliveryId + " updated" + updatedStatus + ".", "success");
                }
            }
        } catch (error) {
            if (error instanceof LocationUnavailable) {
                setDeliveryFeedback(error.message, "error");
            } else {
                clearDelivery();
                setDeliveryFeedback("We couldn't confirm the delivery update.", "error");
            }
        } finally {
            deliveryActionPending = false;
            updateActionControls();
            queuePoll(0);
        }
    }

    for (const button of deliveryButtons) {
        if (button.type === "button") {
            button.addEventListener("click", () => advanceDelivery(button));
        }
    }
    for (const form of executionForms) {
        form.addEventListener("submit", (event) => {
            event.preventDefault();
            advanceDelivery(form.querySelector("button"));
        });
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
                const response = await post(dashboard.dataset.loginUrl, {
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
                if (!Number.isSafeInteger(data.user?.id)) {
                    throw new Error("Invalid account response");
                }
                storeToken(data);
                currentUser = data.user;
                signInForm.reset();
                enterAuthState(currentUser.role === "RIDER" ? "ready" : "blocked");
            });
        } catch {
            setFeedback(signInFeedback, "We couldn't sign you in. Try again.");
        } finally {
            setAuthPending(false);
            queuePoll(0);
        }
    });

    signOutButton.addEventListener("click", async () => {
        if (authActionPending || offerAction || deliveryActionPending) {
            return;
        }
        setAuthPending(true);
        setFeedback(sessionFeedback);
        pause();
        setConnection("Signing out");
        try {
            await withAuthLock(async () => {
                let response = await post(dashboard.dataset.logoutUrl, { bearer: accessToken });
                if (response.status === 401) {
                    if (!await renewAccess()) {
                        enterAuthState("signed-out");
                        return;
                    }
                    response = await post(dashboard.dataset.logoutUrl, { bearer: accessToken });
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
