/**
 * Call a function regularly, also while the page is in the background.
 *
 * Browsers slow down the timers of hidden tabs, up to once a minute. Timers in a worker keep going.
 */
export function startTicker(everyMs: number, onTick: () => void) {
    if (typeof Worker === "undefined") {
        const timer = setInterval(onTick, everyMs);
        return () => clearInterval(timer);
    }
    const worker = new Worker(new URL("./ticker.worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = onTick;
    worker.postMessage(everyMs);
    return () => worker.terminate();
}
