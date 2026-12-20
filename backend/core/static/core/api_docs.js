(() => {
    const docs = document.getElementById("swagger-ui");
    const csrfUrl = new URL(docs.dataset.csrfUrl, window.location.href);
    const apiPath = new URL("../..", csrfUrl).pathname;
    const authPath = new URL("..", csrfUrl).pathname;
    const submitLocation = "POST riders/me/location/";
    const bearerOperations = new Set([
        "GET auth/me/", "GET auth/sessions/", "POST auth/logout/",
        "POST auth/logout-all/", "POST auth/change-password/",
        "GET orders/", "POST orders/", "GET riders/me/", "PATCH riders/me/",
        "POST riders/me/go-online/", "POST riders/me/go-offline/",
        submitLocation, "GET riders/offers/", "GET riders/offers/active/",
        "GET rider/deliveries/", "GET rider/deliveries/active/",
        "GET dispatch/orders/", "GET dispatch/riders/",
        "POST dispatch/routes/preview/", "GET dispatch/jobs/", "GET dispatch/escalated/",
        "GET dispatcher/delivery-exceptions/"
    ]);
    const csrfOperations = new Set([
        "POST auth/register/", "POST auth/login/", "POST auth/refresh/",
        "POST auth/logout/", "POST auth/logout-all/", "POST auth/change-password/",
        "POST orders/", "PATCH riders/me/", "POST riders/me/go-online/",
        "POST riders/me/go-offline/", submitLocation,
        "POST dispatch/routes/preview/"
    ]);
    const signedInRead = /^(?:notifications\/(?:unread-count\/)?|analytics\/(?:overview|daily|riders|activity)\/|orders\/summary\/|riders\/me\/performance\/|dispatch\/(?:activity|orders\/[0-9]+)\/)$/;
    const signedInWrite = /^(?:live\/(?:fleet|updates|deliveries\/[0-9]+)\/ticket|notifications\/(?:read-all|[0-9]+\/read)|routes\/preview)\/$/;
    const riderOffer = /^riders\/offers\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\/(?:(accept|reject)\/)?$/;
    const riderDeliveryRead = /^rider\/deliveries\/[0-9]+\/(?:history\/)?$/;
    const riderDeliveryWrite = /^rider\/deliveries\/[0-9]+\/(?:start-pickup|arrive-pickup|confirm-pickup|start-transit|arrive-dropoff|complete|report-exception|start-return|confirm-return)\/$/;
    const customerDeliveryWrite = /^customer\/deliveries\/[0-9]+\/(?:cancel|verification\/generate)\/$/;
    const dispatcherExceptionDecision = /^dispatcher\/exceptions\/[0-9]+\/resolve\/$/;
    const orderDetails = /^orders\/[0-9]+\/$/;
    const orderCancellation = /^orders\/[0-9]+\/cancel\/$/;
    const deliveryCandidates = /^dispatch\/deliveries\/[0-9]+\/candidates\/$/;
    const dispatchJob = /^dispatch\/jobs\/[0-9]+\/(?:attempts\/)?$/;
    const dispatchRetry = /^dispatch\/jobs\/[0-9]+\/retry\/$/;
    const revocationRoutes = new Set(["logout/", "logout-all/", "change-password/"]);
    const sessionPath = /^sessions\/([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\/$/i;
    let accessToken = null;
    let currentSessionId = null;

    function authRoute(url) {
        return url.pathname.startsWith(authPath) ? url.pathname.slice(authPath.length) : "";
    }

    function setHeader(request, name, value) {
        request.headers = request.headers || {};
        for (const oldName of Object.keys(request.headers)) {
            if (oldName.toLowerCase() === name.toLowerCase()) {
                delete request.headers[oldName];
            }
        }
        if (value) {
            request.headers[name] = value;
        }
    }

    function matchSessionId(route) {
        return sessionPath.exec(route)?.[1].toLowerCase();
    }

    function tokenSessionId(token) {
        // This ID only manages the Swagger page state. Django validates the JWT.
        try {
            const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
            const { sid } = JSON.parse(atob(payload));
            return typeof sid === "string" ? sid.toLowerCase() : null;
        } catch {
            return null;
        }
    }

    function responseData(response) {
        const content = response.obj ?? response.body ?? response.data;
        if (typeof content === "string") {
            try {
                return JSON.parse(content);
            } catch {
                return {};
            }
        }
        return content ?? {};
    }

    function stampLocationExample(request) {
        const exampleTime = ui.specSelectors.specJson().getIn([
            "components", "examples", "GujranwalaRiderLocation", "value", "recorded_at"
        ]);
        if (typeof request.body !== "string" || typeof exampleTime !== "string") {
            return;
        }

        let body;
        try {
            body = JSON.parse(request.body);
        } catch {
            return;
        }
        if (body?.recorded_at === exampleTime) {
            body.recorded_at = new Date().toISOString();
            request.body = JSON.stringify(body);
        }
    }

    const ui = SwaggerUIBundle({
        dom_id: "#swagger-ui",
        url: docs.dataset.schemaUrl,
        queryConfigEnabled: false,
        persistAuthorization: false,
        showMutatedRequest: false,
        requestSnippetsEnabled: false,
        plugins: [() => ({ wrapComponents: { curl: () => () => null } })],
        validatorUrl: null,
        deepLinking: true,
        async requestInterceptor(request) {
            const target = new URL(request.url, window.location.href);
            if (target.origin !== window.location.origin) {
                throw new Error("TrackPulse Swagger requests must stay on this site.");
            }

            request.redirect = "error";
            const method = request.method?.toUpperCase();
            const route = target.pathname.startsWith(apiPath) ? target.pathname.slice(apiPath.length) : "";
            const operation = method + " " + route;
            const revokesSession = method === "DELETE" && matchSessionId(authRoute(target));
            const cancelsOrder = method === "POST" && orderCancellation.test(route);
            const readsOrder = method === "GET" && orderDetails.test(route);
            const offerRoute = riderOffer.exec(route);
            const readsRiderOffer = method === "GET" && offerRoute && !offerRoute[1];
            const respondsToOffer = method === "POST" && Boolean(offerRoute?.[1]);
            const readsRiderDelivery = method === "GET" && riderDeliveryRead.test(route);
            const executesRiderDelivery = method === "POST" && riderDeliveryWrite.test(route);
            const updatesCustomerDelivery = method === "POST" && customerDeliveryWrite.test(route);
            const resolvesException = method === "POST" && dispatcherExceptionDecision.test(route);
            const readsCandidates = method === "GET" && deliveryCandidates.test(route);
            const readsDispatchJob = method === "GET" && dispatchJob.test(route);
            const retriesDispatch = method === "POST" && dispatchRetry.test(route);
            const readsSignedIn = method === "GET" && signedInRead.test(route);
            const writesSignedIn = method === "POST" && signedInWrite.test(route);
            const needsBearer = bearerOperations.has(operation) || revokesSession || cancelsOrder ||
                readsOrder || readsRiderOffer || respondsToOffer || readsRiderDelivery ||
                executesRiderDelivery || updatesCustomerDelivery || readsCandidates || readsDispatchJob ||
                retriesDispatch || resolvesException || readsSignedIn || writesSignedIn;
            const needsCsrf = csrfOperations.has(operation) || revokesSession || cancelsOrder ||
                respondsToOffer || executesRiderDelivery || updatesCustomerDelivery || retriesDispatch ||
                resolvesException || writesSignedIn;
            request.credentials = needsCsrf || operation === "GET auth/csrf/" ? "same-origin" : "omit";
            if (!needsBearer) {
                setHeader(request, "Authorization");
            } else if (accessToken) {
                setHeader(request, "Authorization", "Bearer " + accessToken);
            }

            if (!needsCsrf) {
                setHeader(request, "X-CSRFToken");
            } else {
                const response = await fetch(csrfUrl, {
                    credentials: "same-origin",
                    cache: "no-store",
                    redirect: "error"
                });
                if (!response.ok) {
                    throw new Error("Could not obtain a CSRF token.");
                }
                const { csrf_token: token } = await response.json();
                if (typeof token !== "string" || !token) {
                    throw new Error("The CSRF endpoint did not return a token.");
                }
                setHeader(request, "X-CSRFToken", token);
            }
            if (operation === submitLocation || executesRiderDelivery) {
                stampLocationExample(request);
            }
            return request;
        },
        responseInterceptor(response) {
            if (!response.url) {
                return response;
            }
            const target = new URL(response.url, window.location.href);
            if (target.origin !== window.location.origin) {
                return response;
            }
            const route = authRoute(target);
            if (response.status === 200 && (route === "login/" || route === "refresh/")) {
                const { access_token: token } = responseData(response);
                if (typeof token === "string" && token) {
                    accessToken = token;
                    currentSessionId = tokenSessionId(token);
                }
            }
            if (response.status === 200 && route === "sessions/" && !currentSessionId) {
                const { sessions } = responseData(response);
                const id = sessions?.find((session) => session.is_current)?.id;
                currentSessionId = typeof id === "string" ? id.toLowerCase() : null;
            }
            const revokedId = matchSessionId(route);
            if (response.status === 204 && (revocationRoutes.has(route) ||
                (revokedId && (!currentSessionId || revokedId === currentSessionId)))) {
                accessToken = null;
                currentSessionId = null;
                ui.authActions.logout(["bearerAuth"]);
            }
            return response;
        }
    });
})();
