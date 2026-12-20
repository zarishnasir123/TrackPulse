import { Bike, ClipboardList, History, Truck, UserRound } from "lucide-react";
import { NavLink } from "react-router";

import { cn } from "@/lib/utils";

const TABS = [
    { to: "/rider", label: "Today", icon: Bike, end: true },
    { to: "/rider/delivery", label: "Delivery", icon: Truck },
    { to: "/rider/offers", label: "Offers", icon: ClipboardList },
    { to: "/rider/history", label: "History", icon: History },
    { to: "/profile", label: "Profile", icon: UserRound },
];

/** Riders use a phone with one hand, so their pages are at the bottom there. */
export function RiderTabs() {
    return (
        <nav className="grid shrink-0 grid-cols-5 border-t bg-card pb-[env(safe-area-inset-bottom)] lg:hidden" aria-label="Rider">
            {TABS.map(({ to, label, icon: Icon, end }) => (
                <NavLink
                    key={to}
                    to={to}
                    end={end}
                    className={({ isActive }) => cn(
                        "flex h-14 flex-col items-center justify-center gap-1 text-[11px] font-medium text-muted-foreground focus-visible:bg-muted focus-visible:outline-none",
                        isActive && "text-primary",
                    )}
                >
                    <Icon className="size-5" aria-hidden="true" />
                    {label}
                </NavLink>
            ))}
        </nav>
    );
}
