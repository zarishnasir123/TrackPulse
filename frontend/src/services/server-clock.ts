let offset: number | null = null;

/**
 * Learn how far the server's clock is ahead of this device, from the Date header of an answer.
 *
 * The header has no milliseconds, so one answer may put the server up to a second too early. The
 * biggest offset of all answers is the closest one, and it never puts a moment into the future.
 */
export function learnServerTime(dateHeader: unknown) {
    const serverTime = typeof dateHeader === "string" ? Date.parse(dateHeader) : NaN;
    if (!Number.isNaN(serverTime)) {
        offset = Math.max(offset ?? -Infinity, serverTime - Date.now());
    }
}

/** A moment of this device's clock in server time. The server refuses GPS readings from the future. */
export function toServerTime(deviceTime: number) {
    return new Date(deviceTime + (offset ?? 0));
}
