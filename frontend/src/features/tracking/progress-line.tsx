import { useEffect, useState } from "react";

import type { MeasuredRoute, Position } from "@/features/map/geometry";
import type { Glide } from "@/features/map/glide";
import { RouteLine } from "@/features/map/route-line";

const REDRAW_MS = 120;

/** The route of a moving rider. Only this small component is rendered again while the marker moves. */
export function ProgressLine({ glide, route, points, beforeId }: {
    glide: Glide;
    route: MeasuredRoute;
    points: Position[];
    beforeId?: string;
}) {
    const [progress, setProgress] = useState(0);

    useEffect(() => {
        let drawnAt = -Infinity;
        let pending: ReturnType<typeof setTimeout> | undefined;
        const leave = glide.subscribe((frame) => {
            const draw = () => {
                drawnAt = performance.now();
                setProgress(route.totalKm === 0 ? 1 : route.locate(frame).km / route.totalKm);
            };
            clearTimeout(pending);
            const wait = REDRAW_MS - (performance.now() - drawnAt);
            if (wait <= 0) {
                draw();
            } else {
                // The last frame of a movement must not get lost.
                pending = setTimeout(draw, wait);
            }
        });
        return () => {
            clearTimeout(pending);
            leave();
        };
    }, [glide, route]);

    return <RouteLine points={points} progress={progress} beforeId={beforeId} />;
}
