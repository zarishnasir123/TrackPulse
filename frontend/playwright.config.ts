import { defineConfig } from "@playwright/test";

/**
 * These tests drive the whole system: Django, Kafka, Redis, PostgreSQL and all workers have to run.
 * See the README for the steps. They use a browser that is installed already, so nothing is downloaded.
 */
export default defineConfig({
    testDir: "./e2e",
    // The scenarios share riders and a dispatch queue, so they must not run at the same time.
    workers: 1,
    fullyParallel: false,
    retries: 0,
    timeout: 240_000,
    expect: { timeout: 20_000 },
    reporter: [["list"]],
    use: {
        baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:5173",
        channel: process.env.PLAYWRIGHT_CHANNEL ?? "chrome",
        trace: "off",
        screenshot: "only-on-failure",
        // WebGL without a graphics card, so that the maps also work on a build server.
        launchOptions: { args: ["--enable-unsafe-swiftshader"] },
    },
});
