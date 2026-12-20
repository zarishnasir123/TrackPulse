import { CloudOff, RefreshCw } from "lucide-react";
import { useEffect } from "react";
import { type Location, Navigate, Outlet, useLocation } from "react-router";

import { AppShell } from "@/components/layout/app-shell";
import { AuthLayout } from "@/components/layout/auth-layout";
import { Splash } from "@/components/shared/splash";
import { EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { restoreSession, useSession } from "@/features/auth/session";
import type { Role } from "@/types/api";

import { HOME } from "./navigation";

const RETRY_MS = 8000;

function Unreachable() {
    const notice = useSession((state) => state.notice);
    useEffect(() => {
        const timer = setInterval(() => void restoreSession({ quiet: true }), RETRY_MS);
        return () => clearInterval(timer);
    }, []);
    return (
        <main className="flex min-h-dvh items-center justify-center">
            <EmptyState
                page
                icon={CloudOff}
                title="TrackPulse can't be reached"
                action={<Button onClick={() => void restoreSession()}><RefreshCw /> Try again</Button>}
            >
                {notice ?? "The server does not answer."} You are not signed out. This page tries again by itself.
            </EmptyState>
        </main>
    );
}

/**
 * Pages for signed-in users. The guards only decide what to show: every request is checked again
 * by Django, so nothing depends on this code for security.
 */
export function SignedInArea() {
    const { status, mayResume } = useSession();
    const location = useLocation();
    switch (status) {
        case "restoring":
            return <Splash />;
        case "unreachable":
            return <Unreachable />;
        case "signed-out":
            return <Navigate to="/login" replace state={mayResume ? { from: location } : null} />;
        case "signed-in":
            return <AppShell />;
    }
}

/** Pages of one role. Everybody else lands on their own home page. */
export function RoleArea({ roles }: { roles: Role[] }) {
    const role = useSession((state) => state.user!.role);
    return roles.includes(role) ? <Outlet /> : <Navigate to={HOME[role]} replace />;
}

/** Signing in and registering. Signed-in users continue where they wanted to go. */
export function GuestArea() {
    const { status, user } = useSession();
    const from = (useLocation().state as { from?: Location } | null)?.from;
    if (status === "restoring") {
        return <Splash />;
    }
    if (status === "unreachable") {
        return <Unreachable />;
    }
    return user ? <Navigate to={from ?? HOME[user.role]} replace /> : <AuthLayout />;
}

export function OwnHome() {
    const role = useSession((state) => state.user!.role);
    return <Navigate to={HOME[role]} replace />;
}
