import path from "node:path";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
    const env = loadEnv(mode, import.meta.dirname, "");
    // The browser only ever talks to this address. That keeps the refresh cookie, the CSRF check and
    // the WebSocket origin check same-origin, exactly as behind a reverse proxy in production.
    const backend = env.TRACKPULSE_BACKEND_URL || "http://127.0.0.1:8000";
    const proxy = {
        "/api": { target: backend },
        "/ws": { target: backend, ws: true },
    };

    return {
        plugins: [react(), tailwindcss()],
        resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
        // "localhost" tries IPv6 first on Windows, which costs two seconds per request to Django.
        server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
        preview: { host: "127.0.0.1", port: 4173, strictPort: true, proxy },
        // Maps and charts are big, but they are loaded only by the pages that show them.
        build: { chunkSizeWarningLimit: 1100 },
        test: {
            environment: "jsdom",
            globals: true,
            setupFiles: "./src/test/setup.ts",
            include: ["src/**/*.test.{ts,tsx}"],
            restoreMocks: true,
        },
    };
});
