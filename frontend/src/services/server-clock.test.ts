import { learnServerTime, toServerTime } from "./server-clock";

test("a phone whose clock is ahead never reports a moment from the server's future", () => {
    vi.useFakeTimers({ now: Date.parse("2026-12-20T10:00:05.400Z") });
    expect(toServerTime(Date.now()).toISOString()).toBe("2026-12-20T10:00:05.400Z");
    learnServerTime(undefined);
    learnServerTime("not a date");
    // The real server time is 10:00:00.900. The header cuts the milliseconds off.
    learnServerTime("Sun, 20 Dec 2026 10:00:00 GMT");
    expect(toServerTime(Date.now()).toISOString()).toBe("2026-12-20T10:00:00.000Z");
    vi.setSystemTime(Date.parse("2026-12-20T10:00:05.600Z"));
    learnServerTime("Sun, 20 Dec 2026 10:00:01 GMT");
    // Closer to the truth, which is 10:00:01.100, and still not later.
    expect(toServerTime(Date.now()).toISOString()).toBe("2026-12-20T10:00:01.000Z");
    vi.useRealTimers();
});
