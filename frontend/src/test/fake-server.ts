import { AxiosError, type InternalAxiosRequestConfig } from "axios";

import { http } from "@/services/api-client";

type Answer = { status: number; data?: unknown } | Error;
type Handler = (request: InternalAxiosRequestConfig) => Answer | Promise<Answer>;

/** Answers the app's requests in memory. Keys look like "POST /api/auth/login/". */
export function fakeServer(handlers: Record<string, Handler>) {
    const requests: { key: string; request: InternalAxiosRequestConfig }[] = [];
    http.defaults.adapter = async (request) => {
        const key = `${request.method!.toUpperCase()} ${request.url}`;
        requests.push({ key, request });
        const handler = handlers[key] ?? (key === "GET /api/auth/csrf/" ? () => ({ status: 200, data: { csrf_token: "csrf" } }) : null);
        if (!handler) {
            throw new Error(`Unexpected request: ${key}`);
        }
        const answer = await handler(request);
        if (answer instanceof Error) {
            throw new AxiosError(answer.message, "ERR_NETWORK", request);
        }
        const response = { ...answer, data: answer.data, statusText: "", headers: {}, config: request };
        if (answer.status >= 400) {
            throw new AxiosError(`HTTP ${answer.status}`, "ERR_BAD_RESPONSE", request, null, response);
        }
        return response;
    };
    return {
        count: (key: string) => requests.filter((each) => each.key === key).length,
        last: (key: string) => requests.findLast((each) => each.key === key)?.request,
    };
}

export function refused(status: number, code: string, fields?: Record<string, string[]>): Answer {
    return { status, data: { error: { code, message: `Message of ${code}`, fields } } };
}

/** A token like the server's, for the parts that read the account ID from it. */
export function tokenFor(userId: number, number = 1) {
    return `head.${btoa(JSON.stringify({ sub: String(userId), number }))}.signature`;
}
