import { Bike, Car, type LucideIcon, Truck } from "lucide-react";
import { Marker } from "maplibre-gl";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useMap } from "react-map-gl/maplibre";

import { cn } from "@/lib/utils";
import type { VehicleType } from "@/types/api";

import type { Glide } from "./glide";

const VEHICLES: Record<VehicleType, LucideIcon> = { BICYCLE: Bike, MOTORCYCLE: Bike, CAR: Car, "": Truck };

/**
 * Follows a glide without React: up to sixty frames per second only move one element, and nothing
 * else on the page is rendered again.
 */
export function RiderMarker({ glide, vehicle = "", stale = false, label = "Rider" }: {
    glide: Glide;
    vehicle?: VehicleType;
    stale?: boolean;
    label?: string;
}) {
    const { current: map } = useMap();
    const arrow = useRef<HTMLSpanElement>(null);
    const [element] = useState(() => document.createElement("div"));
    const Icon = VEHICLES[vehicle];

    useEffect(() => {
        if (!map) {
            return;
        }
        const marker = new Marker({ element });
        let added = false;
        const leave = glide.subscribe(({ lng, lat, heading }) => {
            marker.setLngLat([lng, lat]);
            if (!added) {
                added = true;
                marker.addTo(map.getMap());
            }
            if (arrow.current) {
                arrow.current.style.transform = `rotate(${heading ?? 0}deg)`;
                arrow.current.style.opacity = heading === null ? "0" : "1";
            }
        });
        return () => {
            leave();
            marker.remove();
        };
    }, [map, glide, element]);

    return createPortal(
        <div role="img" aria-label={label} className={cn("relative z-10 flex size-11 items-center justify-center", stale && "grayscale")}>
            {stale ? null : <span className="absolute inset-0 animate-ping rounded-full bg-rider/35 [animation-duration:2.4s]" />}
            <span ref={arrow} className="absolute inset-0 opacity-0" aria-hidden="true">
                <span className="absolute -top-1 left-1/2 h-0 w-0 -translate-x-1/2 border-x-[7px] border-b-[9px] border-x-transparent border-b-rider drop-shadow-[0_0_1px_rgb(0_0_0/0.7)]" />
            </span>
            <span className="relative flex size-9 items-center justify-center rounded-full border-[3px] border-marker-ring bg-rider text-rider-foreground shadow-[0_2px_6px_rgb(0_0_0/0.45)]">
                <Icon className="size-4.5" aria-hidden="true" />
            </span>
        </div>,
        element,
    );
}
