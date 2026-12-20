import { useEffect, useEffectEvent, useState } from "react";

import { joinChannel, type LiveState } from "@/services/live-connection";
import type { LiveMessage } from "@/services/live-messages";

/** Follow a live channel while the component is on the screen. Without a path nothing is opened. */
export function useLiveChannel(ticketPath: string | null, onMessage: (message: LiveMessage) => void): LiveState {
    const [state, setState] = useState<LiveState>("connecting");
    const receive = useEffectEvent(onMessage);

    useEffect(() => {
        if (ticketPath === null) {
            return;
        }
        return joinChannel(ticketPath, { onMessage: (message) => receive(message), onState: setState });
    }, [ticketPath]);

    return ticketPath === null ? "closed" : state;
}
