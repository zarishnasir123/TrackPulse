import { useEffect } from "react";
import { Outlet, useMatches } from "react-router";

import { Logo } from "@/components/shared/logo";

import type { RouteHandle } from "./breadcrumbs";

const STREETS_ACROSS = [60, 128, 176, 262, 330, 420, 474, 560, 618, 704, 770, 842, 900];
const STREETS_DOWN = [40, 112, 160, 246, 300, 392, 452, 540, 596, 668];
const ROUTE = "M112 618 H230 Q246 618 246 602 V490 Q246 474 262 474 H376 Q392 474 392 458 V278 Q392 262 408 262 H524 Q540 262 540 246 V176";

/** A quiet city at night with one delivery on its way. */
function CityMap() {
    return (
        <svg viewBox="0 0 640 900" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full" aria-hidden="true">
            <g transform="rotate(-13 320 450) translate(-40 -20)" fill="none" strokeLinecap="round">
                <g stroke="#1a2945" strokeWidth="3">
                    {STREETS_ACROSS.map((y) => <path key={y} d={`M-200 ${y}H900`} />)}
                    {STREETS_DOWN.map((x) => <path key={x} d={`M${x} -200V1100`} />)}
                </g>
                <path d="M-200 470C40 440 150 520 330 474S560 372 900 420" stroke="#17344d" strokeWidth="34" />
                <g stroke="#263b5e" strokeWidth="8">
                    <path d="M-200 262H900M392 -200V1100M-200 704H900" />
                </g>
                <path d={ROUTE} stroke="#3cc5c3" strokeWidth="14" opacity="0.16" />
                <path d={ROUTE} stroke="#3cc5c3" strokeWidth="4.500" />
                <circle cx="112" cy="618" r="9" fill="#101b2f" stroke="#3cc5c3" strokeWidth="4.500" />
                <g className="motion-reduce:hidden">
                    <circle r="17" fill="#3cc5c3" opacity="0.220">
                        <animateMotion dur="16s" repeatCount="indefinite" path={ROUTE} />
                    </circle>
                    <circle r="8" fill="#ffffff" stroke="#0a7783" strokeWidth="4">
                        <animateMotion dur="16s" repeatCount="indefinite" path={ROUTE} />
                    </circle>
                </g>
                <g transform="translate(540 176) rotate(13)">
                    <path d="M0 0C-14 -14 -20 -22 -20 -33A20 20 0 0 1 20 -33C20 -22 14 -14 0 0Z" fill="#f0b64c" />
                    <circle cy="-33" r="7.500" fill="#101b2f" />
                </g>
            </g>
        </svg>
    );
}

export function AuthLayout() {
    const title = (useMatches().at(-1)?.handle as RouteHandle | undefined)?.title;
    useEffect(() => {
        document.title = typeof title === "string" ? `${title} · TrackPulse` : "TrackPulse";
    }, [title]);

    return (
        <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(30rem,0.8fr)]">
            <aside className="relative hidden overflow-hidden bg-sidebar text-white lg:flex lg:flex-col lg:justify-between">
                <CityMap />
                <div className="absolute inset-0 bg-linear-to-t from-sidebar via-sidebar/40 via-35% to-transparent" />
                <Logo className="relative p-10" />
                <div className="relative max-w-lg p-10">
                    <p className="font-display text-2xl leading-snug font-semibold text-balance">
                        One live map for customers, riders and dispatchers.
                    </p>
                    <p className="mt-2 text-sidebar-foreground">
                        Place an order, follow it street by street, and step in the moment something goes wrong.
                    </p>
                </div>
            </aside>
            <main className="flex flex-col bg-card">
                <div className="flex h-14 items-center bg-sidebar px-5 text-white lg:hidden"><Logo /></div>
                <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-5 py-10">
                    <Outlet />
                </div>
            </main>
        </div>
    );
}
