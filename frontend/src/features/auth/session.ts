import { create } from "zustand";

import { queryClient } from "@/app/query-client";
import {
    ApiError,
    errorText,
    http,
    renewAccessToken,
    setAccessToken,
    setRenewedHandler,
    setSessionOverHandler,
    tokenUserId,
} from "@/services/api-client";
import type { User } from "@/types/api";

interface SessionState {
    status: "restoring" | "unreachable" | "signed-out" | "signed-in";
    user: User | null;
    /** Why the login page appeared without being asked for, or why the session can't be continued yet. */
    notice: string | null;
    /** Whether the next sign-in continues on the same page. Not after somebody left on purpose. */
    mayResume: boolean;
}

export const useSession = create<SessionState>(() => ({ status: "restoring", user: null, notice: null, mayResume: true }));

const cleanups = new Set<() => void>();
// Tabs of one browser profile share the refresh cookie, so they also have to share the session.
const otherTabs = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("trackpulse-session");

/** Register what has to stop or be forgotten when the user is gone, such as GPS or live connections. */
export function onSignedOut(cleanup: () => void) {
    cleanups.add(cleanup);
    return () => cleanups.delete(cleanup);
}

function enter(user: User) {
    useSession.setState({ status: "signed-in", user, notice: null });
}

function leave(notice: string | null, tellOtherTabs = true) {
    if (useSession.getState().status === "signed-out") {
        return;
    }
    setAccessToken(null);
    useSession.setState({ status: "signed-out", user: null, notice, mayResume: notice !== null });
    cleanups.forEach((cleanup) => cleanup());
    queryClient.clear();
    if (tellOtherTabs) {
        otherTabs?.postMessage("signed-out");
    }
}

/** Continue the session of this browser after a reload, if there is one. */
export async function restoreSession({ quiet = false } = {}) {
    if (!quiet) {
        useSession.setState({ status: "restoring", notice: null });
    }
    try {
        if (!(await renewAccessToken())) {
            useSession.setState({ status: "signed-out", user: null, notice: null });
            return;
        }
        const { data } = await http.get<{ user: User }>("/api/auth/me/");
        enter(data.user);
    } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
            useSession.setState({ status: "signed-out", user: null, notice: null });
        } else {
            useSession.setState({ status: "unreachable", user: null, notice: errorText(error) });
        }
    }
}

export async function signIn(email: string, password: string) {
    const { data } = await http.post<{ access_token: string; user: User }>(
        "/api/auth/login/", { email, password }, { anonymous: true },
    );
    setAccessToken(data.access_token);
    enter(data.user);
    otherTabs?.postMessage("signed-in");
    return data.user;
}

export interface Registration {
    username: string;
    email: string;
    password1: string;
    password2: string;
}

/**
 * Customers can register themselves. Riders and dispatchers get their accounts from an administrator.
 * Signing in is the next, separate step, on the login page.
 */
export async function register(account: Registration) {
    const { data } = await http.post<{ user: User }>("/api/auth/register/", account, { anonymous: true });
    return data.user;
}

export async function signOut() {
    await http.post("/api/auth/logout/");
    leave(null);
}

export async function signOutEverywhere() {
    await http.post("/api/auth/logout-all/");
    leave("You are signed out on all devices.");
}

export async function changePassword(passwords: Record<"current_password" | "new_password" | "new_password_confirmation", string>) {
    await http.post("/api/auth/change-password/", passwords);
    leave("Your password is changed. Sign in with the new one.");
}

setSessionOverHandler(() => leave("Your session has ended. Sign in again to continue."));

setRenewedHandler(() => {
    const { user } = useSession.getState();
    if (user && tokenUserId() !== user.id) {
        // Another account signed in in another tab. Start over, so that nothing of this user stays on the screen.
        window.location.reload();
    }
});

otherTabs?.addEventListener("message", ({ data }) => {
    const { status } = useSession.getState();
    if (data === "signed-out" && status === "signed-in") {
        leave("You signed out in another tab.", false);
    } else if (data === "signed-in" && status === "signed-out") {
        void restoreSession();
    } else if (data === "signed-in" && status === "signed-in") {
        window.location.reload();
    }
});
