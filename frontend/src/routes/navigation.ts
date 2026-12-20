import {
    BarChart3,
    Bell,
    Bike,
    ClipboardList,
    Gauge,
    History,
    LayoutDashboard,
    type LucideIcon,
    Map,
    Package,
    PackagePlus,
    Radar,
    ShieldAlert,
    Truck,
    UserRound,
    Users,
    Waypoints,
} from "lucide-react";

import type { Role } from "@/types/api";

export interface NavItem {
    to: string;
    label: string;
    icon: LucideIcon;
    /** Active on exactly this address only, not on the pages below it. */
    end?: boolean;
}

interface NavSection {
    title?: string;
    items: NavItem[];
}

export const HOME: Record<Role, string> = {
    CUSTOMER: "/customer", RIDER: "/rider", DISPATCHER: "/dispatch", ADMIN: "/dispatch",
};

export const ROLE_LABELS: Record<Role, string> = {
    CUSTOMER: "Customer", RIDER: "Rider", DISPATCHER: "Dispatcher", ADMIN: "Administrator",
};

const account: NavSection = {
    title: "Account",
    items: [
        { to: "/notifications", label: "Notifications", icon: Bell },
        { to: "/profile", label: "Profile", icon: UserRound },
    ],
};

const staff = (role: "DISPATCHER" | "ADMIN"): NavSection[] => [
    {
        title: "Operations",
        items: [
            { to: "/dispatch", label: "Command center", icon: Radar, end: true },
            { to: "/dispatch/fleet", label: "Live fleet", icon: Map },
            // The API reserves these two for dispatchers.
            ...(role === "DISPATCHER" ? [
                { to: "/dispatch/jobs", label: "Dispatch queue", icon: Waypoints },
                { to: "/dispatch/exceptions", label: "Exceptions", icon: ShieldAlert },
            ] : []),
            { to: "/dispatch/orders", label: "Orders", icon: Package },
            { to: "/dispatch/riders", label: "Riders", icon: Users },
        ],
    },
    { title: "Insights", items: [{ to: "/dispatch/analytics", label: "Analytics", icon: BarChart3 }] },
    account,
];

export const NAVIGATION: Record<Role, NavSection[]> = {
    CUSTOMER: [
        {
            title: "Deliveries",
            items: [
                { to: "/customer", label: "Overview", icon: LayoutDashboard, end: true },
                { to: "/customer/new", label: "New order", icon: PackagePlus },
                { to: "/customer/active", label: "Active deliveries", icon: Truck },
                { to: "/customer/orders", label: "My orders", icon: Package },
                { to: "/customer/history", label: "Delivery history", icon: History },
            ],
        },
        account,
    ],
    RIDER: [
        {
            title: "Work",
            items: [
                { to: "/rider", label: "Today", icon: Bike, end: true },
                { to: "/rider/delivery", label: "Active delivery", icon: Truck },
                { to: "/rider/offers", label: "Offers", icon: ClipboardList },
                { to: "/rider/history", label: "History", icon: History },
                { to: "/rider/performance", label: "Performance", icon: Gauge },
            ],
        },
        account,
    ],
    DISPATCHER: staff("DISPATCHER"),
    ADMIN: staff("ADMIN"),
};
