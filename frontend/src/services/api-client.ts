import axios, { type AxiosError, type InternalAxiosRequestConfig, isAxiosError, isCancel } from "axios";

import { config } from "./env";
import { learnServerTime } from "./server-clock";

declare module "axios" {
    interface AxiosRequestConfig {
        /** A request without an access token, such as signing in. A 401 is then a normal answer. */
        anonymous?: boolean;
        /** Set by the client itself, so that it tries every request at most once more. */
        renewed?: boolean;
        freshCsrf?: boolean;
    }
}

/** Every failed request ends as one of these. Status 0 means that the server was not reached. */
export class ApiError extends Error {
    constructor(
        readonly status: number,
        readonly code: string,
        message: string,
        readonly fields: Record<string, string[]> = {},
    ) {
        super(message);
        this.name = "ApiError";
    }

    /** Whether the same request may work in a moment. */
    get isTemporary() {
        return this.status === 0 || this.status === 429 || this.status >= 500;
    }
}

const FALLBACK_MESSAGES: Record<number, string> = {
    0: "TrackPulse can't be reached. Check your connection.",
    403: "You don't have access to this.",
    404: "This doesn't exist any more.",
    409: "Something has changed in the meantime.",
    429: "Too many requests. Wait a moment and try again.",
    503: "This service is unavailable right now. Try again in a moment.",
};

export function toApiError(error: unknown): ApiError {
    if (error instanceof ApiError) {
        return error;
    }
    if (!isAxiosError(error)) {
        return new ApiError(0, "unexpected_error", "Something went wrong. Try again.");
    }
    const status = error.response?.status ?? 0;
    const body = (error.response?.data as { error?: { code?: string; message?: string; fields?: unknown } })?.error;
    const fields = body?.fields && typeof body.fields === "object" ? (body.fields as Record<string, string[]>) : {};
    const fallback = FALLBACK_MESSAGES[status] ?? "Something went wrong on the server. Try again.";
    return new ApiError(status, body?.code ?? `http_${status}`, body?.message ?? fallback, fields);
}

/** The first message that belongs to a field, or the general one. */
export function errorText(error: unknown) {
    const { fields, message } = toApiError(error);
    return Object.values(fields).flat()[0] ?? message;
}

// The access token lives in this module only. It is never stored, so no other script can read it
// later, and a reload gets a new one with the HttpOnly refresh cookie.
let accessToken: string | null = null;
let csrfToken: Promise<string> | null = null;
let renewal: Promise<boolean> | null = null;
let onSessionOver: () => void = () => {};
let onRenewed: () => void = () => {};

export function setAccessToken(token: string | null) {
    accessToken = token;
    // Django changes the CSRF token when somebody signs in.
    csrfToken = null;
}

export function hasAccessToken() {
    return accessToken !== null;
}

/** Called once when the server has ended the session: expired, revoked or signed out elsewhere. */
export function setSessionOverHandler(handler: () => void) {
    onSessionOver = handler;
}

/** Called after every renewal. Another tab may have signed in with another account in the meantime. */
export function setRenewedHandler(handler: () => void) {
    onRenewed = handler;
}

/** The account an access token belongs to. The server checks the signature, this only reads it. */
export function tokenUserId(token = accessToken): number | null {
    try {
        const payload = token!.split(".")[1]!.replace(/-/g, "+").replace(/_/g, "/");
        return Number((JSON.parse(atob(payload)) as { sub: string }).sub) || null;
    } catch {
        return null;
    }
}

export const http = axios.create({
    baseURL: config.apiBaseUrl,
    timeout: 15_000,
    withCredentials: config.apiBaseUrl !== "",
    headers: { Accept: "application/json" },
});

function readCsrfToken() {
    csrfToken ??= http
        .get<{ csrf_token: string }>("/api/auth/csrf/", { anonymous: true })
        .then(({ data }) => data.csrf_token)
        .catch((error: unknown) => {
            csrfToken = null;
            throw error;
        });
    return csrfToken;
}

/**
 * Get a new access token with the refresh cookie. Return false if the session is over.
 *
 * The server accepts every refresh token once. A second use looks like theft, and it revokes the
 * whole session. So there is one renewal at a time: the shared promise covers this tab, and the
 * browser's lock covers the other tabs, which share the cookie.
 */
export function renewAccessToken(): Promise<boolean> {
    const renew = async () => {
        try {
            const { data } = await http.post<{ access_token: string }>("/api/auth/refresh/", undefined, { anonymous: true });
            accessToken = data.access_token;
            onRenewed();
            return true;
        } catch (error) {
            if (toApiError(error).status === 401) {
                accessToken = null;
                return false;
            }
            // The server did not answer. That says nothing about the session, so keep it.
            throw error;
        }
    };
    renewal ??= (navigator.locks ? navigator.locks.request("trackpulse-auth", renew) : renew()).finally(() => {
        renewal = null;
    });
    return renewal;
}

http.interceptors.request.use(async (request) => {
    if (!["get", "head", "options"].includes(request.method?.toLowerCase() ?? "get")) {
        request.headers.set("X-CSRFToken", await readCsrfToken());
    }
    if (accessToken && !request.anonymous) {
        request.headers.set("Authorization", `Bearer ${accessToken}`);
    }
    return request;
});

http.interceptors.response.use((response) => {
    // Django's development server sends no Date. Its answers expire at the moment they are made.
    learnServerTime(response.headers.date ?? response.headers.expires);
    return response;
}, async (error: AxiosError) => {
    if (isCancel(error)) {
        throw error;
    }
    const failure = toApiError(error);
    const request = error.config as InternalAxiosRequestConfig | undefined;

    // Both cases were refused before the server did anything, so sending them again is safe.
    if (request && failure.code === "csrf_failed" && !request.freshCsrf) {
        csrfToken = null;
        return http({ ...request, freshCsrf: true });
    }
    if (request && failure.status === 401 && !request.anonymous && !request.renewed) {
        if (await renewAccessToken()) {
            return http({ ...request, renewed: true });
        }
        onSessionOver();
    }
    throw failure;
});
