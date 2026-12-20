import { Menu, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { Outlet, useNavigation } from "react-router";

import { ConnectionIndicator } from "@/components/shared/connection-indicator";
import { Logo } from "@/components/shared/logo";
import { ListSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { useSession } from "@/features/auth/session";
import { useLiveUpdates } from "@/features/notifications/live-updates";
import { NotificationBell } from "@/features/notifications/notification-bell";
import { cn } from "@/lib/utils";
import { config } from "@/services/env";
import { toggleSidebar, useUi } from "@/stores/ui-store";
import type { Role } from "@/types/api";

import { Breadcrumbs } from "./breadcrumbs";
import { NavList } from "./nav-list";
import { ProfileMenu } from "./profile-menu";
import { RiderTabs } from "./rider-tabs";

const RiderDuty = lazy(() => import("@/features/rider/rider-duty"));

function Sidebar({ role }: { role: Role }) {
    const collapsed = useUi((state) => state.sidebarCollapsed);
    return (
        <aside aria-label="Menu" className={cn(
            "hidden shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-[width] duration-200 lg:flex",
            collapsed ? "w-16" : "w-60",
        )}>
            <div className="flex h-14 items-center overflow-hidden border-b border-sidebar-border px-5 text-white">
                <Logo compact={collapsed} />
            </div>
            <NavList role={role} collapsed={collapsed} />
            <div className="border-t border-sidebar-border p-3">
                {config.demoMode && !collapsed ? (
                    <p className="mb-2 rounded-md bg-sidebar-accent/60 px-2.5 py-1.5 text-xs text-sidebar-muted">
                        Demo mode: riders can simulate GPS
                    </p>
                ) : null}
                <button
                    type="button"
                    onClick={toggleSidebar}
                    aria-expanded={!collapsed}
                    className="flex h-9 w-full items-center gap-3 overflow-hidden rounded-md px-2.5 text-sidebar-muted transition-colors hover:bg-sidebar-accent/60 hover:text-white focus-visible:ring-2 focus-visible:ring-sidebar-primary focus-visible:outline-none"
                >
                    {collapsed ? <PanelLeftOpen className="size-4.5 shrink-0" /> : <PanelLeftClose className="size-4.5 shrink-0" />}
                    <span className={collapsed ? "sr-only" : undefined}>{collapsed ? "Expand sidebar" : "Collapse"}</span>
                </button>
            </div>
        </aside>
    );
}

function MobileMenu({ role }: { role: Role }) {
    const [open, setOpen] = useState(false);
    return (
        <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger asChild>
                <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu"><Menu /></Button>
            </SheetTrigger>
            <SheetContent side="left" className="w-64 gap-0 border-sidebar-border bg-sidebar p-0 text-sidebar-foreground">
                <SheetTitle className="flex h-14 items-center border-b border-sidebar-border px-5 text-white"><Logo /></SheetTitle>
                <SheetDescription className="sr-only">Pages of TrackPulse</SheetDescription>
                <NavList role={role} onNavigate={() => setOpen(false)} />
            </SheetContent>
        </Sheet>
    );
}

/** The frame around every page of a signed-in user. It also holds the one connection for notifications. */
export function AppShell() {
    const role = useSession((state) => state.user!.role);
    const live = useLiveUpdates();
    const loading = useNavigation().state === "loading";

    return (
        <div className="flex h-dvh overflow-hidden">
            <a
                href="#main"
                className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
            >
                Skip to content
            </a>
            <Sidebar role={role} />
            <div className="flex min-w-0 flex-1 flex-col">
                <header className="relative flex h-14 shrink-0 items-center gap-2 border-b bg-card px-3 sm:px-4">
                    <MobileMenu role={role} />
                    <Breadcrumbs />
                    <div className="ml-auto flex items-center gap-1">
                        <ConnectionIndicator state={live} title="Notifications and numbers update by themselves" className="mr-1 hidden sm:inline-flex" />
                        <NotificationBell />
                        <ProfileMenu />
                    </div>
                    {loading ? (
                        <div className="absolute inset-x-0 -bottom-px h-0.5 overflow-hidden" aria-hidden="true">
                            <div className="h-full w-1/3 animate-[loading_1s_ease-in-out_infinite] bg-primary" />
                        </div>
                    ) : null}
                </header>
                <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto outline-none">
                    <Suspense fallback={<ListSkeleton className="p-6" />}>
                        <Outlet />
                    </Suspense>
                </main>
                {role === "RIDER" ? (
                    <>
                        <RiderTabs />
                        <Suspense><RiderDuty /></Suspense>
                    </>
                ) : null}
            </div>
        </div>
    );
}
