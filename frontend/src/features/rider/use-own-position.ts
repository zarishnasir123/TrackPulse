import { useEffect, useState } from "react";

import { Glide } from "@/features/map/glide";
import { useGps } from "@/features/rider/gps/gps";

export interface MapPosition {
    lng: number;
    lat: number;
    receivedAt: number;
    glideMs: number;
}

/** The rider's own position from this device, in the form that the map needs. */
export function useOwnPosition() {
    const [glide] = useState(() => new Glide());
    const [position, setPosition] = useState<MapPosition | null>(null);

    useEffect(() => {
        const accept = (fix: ReturnType<typeof useGps.getState>["fix"]) => {
            setPosition(fix && { lng: fix.lng, lat: fix.lat, receivedAt: fix.at, glideMs: glide.moveTo(fix) });
            if (!fix) {
                glide.reset();
            }
        };
        accept(useGps.getState().fix);
        return useGps.subscribe((state, previous) => {
            if (state.fix !== previous.fix) {
                accept(state.fix);
            }
        });
    }, [glide]);

    return { glide, position };
}
