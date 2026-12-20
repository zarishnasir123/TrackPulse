import { createBrowserRouter } from "react-router";

import { NotFound, PageCrash } from "@/components/shared/page-crash";
import { Splash } from "@/components/shared/splash";

import { GuestArea, OwnHome, RoleArea, SignedInArea } from "./guards";

const orderTitle = ({ orderId }: Record<string, string | undefined>) => `Order #${orderId}`;

// Every page is its own chunk, so a customer never downloads the dispatchers' charts.
export const router = createBrowserRouter([
    {
        errorElement: <PageCrash fullScreen />,
        hydrateFallbackElement: <Splash />,
        children: [
            {
                element: <GuestArea />,
                children: [
                    { path: "login", handle: { title: "Sign in" }, lazy: () => import("@/features/auth/login-page") },
                    { path: "register", handle: { title: "Create account" }, lazy: () => import("@/features/auth/register-page") },
                ],
            },
            {
                element: <SignedInArea />,
                children: [
                    {
                        // A crash of one page leaves the menu usable.
                        errorElement: <PageCrash />,
                        children: [
                            { index: true, element: <OwnHome /> },
                            { path: "notifications", handle: { title: "Notifications" }, lazy: () => import("@/features/notifications/notifications-page") },
                            { path: "profile", handle: { title: "Profile" }, lazy: () => import("@/features/auth/profile-page") },
                            {
                                path: "customer",
                                element: <RoleArea roles={["CUSTOMER"]} />,
                                children: [
                                    { index: true, handle: { title: "Overview" }, lazy: () => import("@/features/orders/customer-overview") },
                                    { path: "new", handle: { title: "New order" }, lazy: () => import("@/features/orders/new-order-page") },
                                    { path: "active", handle: { title: "Active deliveries" }, lazy: () => import("@/features/orders/active-orders-page") },
                                    { path: "history", handle: { title: "Delivery history" }, lazy: () => import("@/features/orders/history-page") },
                                    {
                                        path: "orders",
                                        handle: { title: "My orders" },
                                        children: [
                                            { index: true, lazy: () => import("@/features/orders/my-orders-page") },
                                            {
                                                path: ":orderId",
                                                handle: { title: orderTitle },
                                                children: [
                                                    { index: true, lazy: () => import("@/features/orders/order-page") },
                                                    { path: "track", handle: { title: "Live tracking" }, lazy: () => import("@/features/tracking/tracking-page") },
                                                ],
                                            },
                                        ],
                                    },
                                ],
                            },
                            {
                                path: "rider",
                                element: <RoleArea roles={["RIDER"]} />,
                                children: [
                                    { index: true, handle: { title: "Today" }, lazy: () => import("@/features/rider/rider-home") },
                                    { path: "delivery", handle: { title: "Active delivery" }, lazy: () => import("@/features/rider/delivery-page") },
                                    { path: "offers", handle: { title: "Offers" }, lazy: () => import("@/features/rider/offers-page") },
                                    { path: "history", handle: { title: "History" }, lazy: () => import("@/features/rider/history-page") },
                                    { path: "performance", handle: { title: "Performance" }, lazy: () => import("@/features/rider/performance-page") },
                                ],
                            },
                            {
                                path: "dispatch",
                                element: <RoleArea roles={["DISPATCHER", "ADMIN"]} />,
                                children: [
                                    { index: true, handle: { title: "Command center" }, lazy: () => import("@/features/dispatch/command-center") },
                                    { path: "fleet", handle: { title: "Live fleet" }, lazy: () => import("@/features/fleet/fleet-page") },
                                    {
                                        // The API allows these two only to dispatchers.
                                        element: <RoleArea roles={["DISPATCHER"]} />,
                                        children: [
                                            { path: "jobs", handle: { title: "Dispatch queue" }, lazy: () => import("@/features/dispatch/jobs-page") },
                                            { path: "exceptions", handle: { title: "Exceptions" }, lazy: () => import("@/features/dispatch/exceptions-page") },
                                        ],
                                    },
                                    {
                                        path: "orders",
                                        handle: { title: "Orders" },
                                        children: [
                                            { index: true, lazy: () => import("@/features/dispatch/orders-page") },
                                            { path: ":orderId", handle: { title: orderTitle }, lazy: () => import("@/features/dispatch/order-page") },
                                        ],
                                    },
                                    { path: "riders", handle: { title: "Riders" }, lazy: () => import("@/features/dispatch/riders-page") },
                                    { path: "analytics", handle: { title: "Analytics" }, lazy: () => import("@/features/analytics/analytics-page") },
                                ],
                            },
                            { path: "*", element: <NotFound /> },
                        ],
                    },
                ],
            },
        ],
    },
]);
