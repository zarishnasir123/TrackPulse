import { Menu, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Outlet, useNavigation } from "react-router";

import { ConnectionIndicator } from "@/components/shared/connection-indicator";
import { Logo } from "@/components/shared/logo";
import { ListSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useSession } from "@/features/auth/session";
import { useLiveUpdates } from "@/features/notifications/live-updates";
import { NotificationBell } from "@/features/notifications/notification-bell";
import { cn } from "@/lib/utils";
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
        <aside id="app-sidebar" aria-label="Menu" className={cn(
            "hidden shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-[width] duration-200 lg:flex",
            collapsed ? "w-16" : "w-60",
        )}>
            <div className="flex h-14 items-center overflow-hidden border-b border-sidebar-border px-5 text-white">
                <Logo compact={collapsed} />
            </div>
            <NavList role={role} collapsed={collapsed} />
        </aside>
    );
}

/** Makes room for wide pages, such as the maps. The choice is kept in this browser, and Ctrl+B does the same. */
function SidebarToggle() {
    const collapsed = useUi((state) => state.sidebarCollapsed);
    const label = collapsed ? "Expand the menu" : "Minimize the menu";
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="ghost" size="icon" className="hidden text-muted-foreground lg:inline-flex"
                    aria-label={label} aria-expanded={!collapsed} aria-controls="app-sidebar" onClick={toggleSidebar}
                >
                    {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
                </Button>
            </TooltipTrigger>
            <TooltipContent side="bottom">
                {label} <kbd className="ml-1 rounded border border-current/30 px-1 font-sans text-[10px] opacity-80">Ctrl B</kbd>
            </TooltipContent>
        </Tooltip>
    );
}

/** Ctrl+B or Cmd+B, as in many editors. Not while somebody types. */
function useSidebarShortcut() {
    useEffect(() => {
        const onKey = (event: KeyboardEvent) => {
            if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey || event.key.toLowerCase() !== "b") {
                return;
            }
            if (event.target instanceof Element && event.target.closest("input, textarea, select, [contenteditable='true']")) {
                return;
            }
            event.preventDefault();
            toggleSidebar();
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, []);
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
    useSidebarShortcut();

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
                    <SidebarToggle />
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
