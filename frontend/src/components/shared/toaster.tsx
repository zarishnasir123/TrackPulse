import type { CSSProperties } from "react";
import { Toaster as Sonner } from "sonner";

import { useUi } from "@/stores/ui-store";

/** Messages appear below the header. The bottom belongs to the riders' tabs and buttons. */
export function Toaster() {
    const dark = useUi((state) => state.dark);
    return (
        <Sonner
            theme={dark ? "dark" : "light"}
            position="top-right"
            offset={{ top: 68, right: 16 }}
            mobileOffset={{ top: 64, left: 12, right: 12 }}
            closeButton
            style={{
                "--normal-bg": "var(--popover)",
                "--normal-text": "var(--popover-foreground)",
                "--normal-border": "var(--border)",
                "--border-radius": "var(--radius)",
                fontFamily: "inherit",
            } as CSSProperties}
            toastOptions={{ classNames: { description: "text-muted-foreground!", actionButton: "bg-primary! text-primary-foreground!" } }}
        />
    );
}
