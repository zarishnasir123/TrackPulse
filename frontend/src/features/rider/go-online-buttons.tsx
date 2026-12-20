import { FlaskConical, LocateFixed } from "lucide-react";

import { Button } from "@/components/ui/button";
import { config } from "@/services/env";

import type { GpsSource } from "./gps/gps";

/** The two ways to get a position. The second one is for trying things out at a desk. */
export function GoOnlineButtons({ busy, onStart, online = false }: {
    busy: boolean;
    onStart: (source: GpsSource) => void;
    /** Already online, only the position is missing. */
    online?: boolean;
}) {
    return (
        <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            <Button size="lg" className="h-12 sm:flex-1" disabled={busy} onClick={() => onStart("phone")}>
                <LocateFixed /> {online ? "Report my position" : "Go online"}
            </Button>
            {config.demoMode ? (
                <Button size="lg" variant="outline" className="h-12 sm:flex-1" disabled={busy} onClick={() => onStart("simulator")}>
                    <FlaskConical /> {online ? "Use simulated GPS" : "Go online with simulated GPS"}
                </Button>
            ) : null}
        </div>
    );
}
