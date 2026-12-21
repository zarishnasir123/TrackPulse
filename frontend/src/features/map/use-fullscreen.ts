import { useEffect, useState } from "react";

/** For the element that covers everything in full screen mode. */
export const FULLSCREEN = "fixed inset-0 z-40";

/**
 * Let a part of the page cover everything. The page itself goes to full screen, not the map alone,
 * because dialogs and messages would be invisible otherwise.
 */
export function useFullscreen() {
    const [fullscreen, setFullscreen] = useState(false);

    useEffect(() => {
        if (!fullscreen) {
            return;
        }
        const leave = () => {
            if (!document.fullscreenElement) {
                setFullscreen(false);
            }
        };
        // Phones that know no full screen mode still get the bigger map, and Escape still ends it.
        const escape = (event: KeyboardEvent) => {
            if (event.key === "Escape" && !document.fullscreenElement) {
                setFullscreen(false);
            }
        };
        document.addEventListener("fullscreenchange", leave);
        document.addEventListener("keydown", escape);
        return () => {
            document.removeEventListener("fullscreenchange", leave);
            document.removeEventListener("keydown", escape);
            if (document.fullscreenElement) {
                void document.exitFullscreen();
            }
        };
    }, [fullscreen]);

    const toggle = () => {
        setFullscreen(!fullscreen);
        if (!fullscreen) {
            void document.documentElement.requestFullscreen?.().catch(() => {});
        }
    };
    return [fullscreen, toggle] as const;
}
