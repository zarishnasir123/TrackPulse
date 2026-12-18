(() => {
    "use strict";

    const options = Object.freeze({
        cache: "no-store",
        credentials: "same-origin",
        mode: "same-origin",
        redirect: "error",
    });

    function dashboardRequests(csrfUrl) {
        let authQueue = Promise.resolve();

        function withAuthLock(action) {
            // Dashboard tabs share the rotating account refresh cookie.
            const run = () => navigator.locks
                ? navigator.locks.request("trackpulse-rider-auth", action)
                : action();
            const result = authQueue.then(run, run);
            authQueue = result.catch(() => {});
            return result;
        }

        function read(url, signal, bearer) {
            return fetch(url, {
                ...options,
                headers: { Accept: "application/json", Authorization: "Bearer " + bearer },
                signal,
            });
        }

        async function post(url, { body, bearer } = {}) {
            const csrf = await fetch(csrfUrl, {
                ...options,
                headers: { Accept: "application/json" },
            });
            if (!csrf.ok) {
                throw new Error("CSRF request failed");
            }
            const { csrf_token: csrfToken } = await csrf.json();
            const headers = { Accept: "application/json", "X-CSRFToken": csrfToken };
            if (body !== undefined) {
                headers["Content-Type"] = "application/json";
            }
            if (bearer) {
                headers.Authorization = "Bearer " + bearer;
            }
            return fetch(url, {
                ...options,
                method: "POST",
                headers,
                body: body === undefined ? undefined : JSON.stringify(body),
            });
        }

        return { post, read, withAuthLock };
    }

    async function dashboardError(response, fallback) {
        const { error } = await response.json().catch(() => ({}));
        if (error?.code === "validation_error") {
            const detail = Object.values(error.fields || {}).flat()
                .find((message) => typeof message === "string");
            if (detail) {
                return detail;
            }
        }
        return typeof error?.message === "string" ? error.message : fallback;
    }

    window.trackPulseDashboard = Object.freeze({ dashboardRequests, dashboardError });
})();