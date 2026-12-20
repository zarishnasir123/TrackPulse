import "@fontsource-variable/inter/index.css";
import "@fontsource-variable/manrope/index.css";
import "@/styles/index.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "@/app/app";
import { onSignedOut, restoreSession } from "@/features/auth/session";
import { closeAllChannels } from "@/services/live-connection";

// Nothing of a user may keep running after they are gone.
onSignedOut(closeAllChannels);
void restoreSession();

createRoot(document.getElementById("root")!).render(
    <StrictMode>
        <App />
    </StrictMode>,
);
