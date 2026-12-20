import { type Frame, Glide } from "./glide";

const start = { lng: 74.19, lat: 32.17 };
/** About 94 metres to the east. */
const next = { lng: 74.191, lat: 32.17 };

function watched(glide = new Glide(() => false)) {
    const frames: Frame[] = [];
    glide.subscribe((frame) => frames.push(frame));
    return { glide, frames, last: () => frames.at(-1)! };
}

beforeEach(() => void vi.useFakeTimers({ toFake: ["performance", "requestAnimationFrame", "cancelAnimationFrame", "Date"] }));
afterEach(() => void vi.useRealTimers());

test("the marker moves steadily from one reported position to the next and then stands still", () => {
    const { glide, frames, last } = watched();
    expect(glide.moveTo(start)).toBe(0);
    vi.advanceTimersByTime(3000);
    expect(glide.moveTo(next)).toBe(3000);
    vi.advanceTimersByTime(1500);
    expect(last().lng).toBeCloseTo(74.1905, 4);
    expect(last().heading).toBeCloseTo(90, 0);
    vi.advanceTimersByTime(1600);
    expect(last()).toMatchObject(next);

    // No new position: nothing is made up.
    const count = frames.length;
    vi.advanceTimersByTime(10_000);
    expect(frames).toHaveLength(count);
});

test("a position that comes early turns the marker around without a jump", () => {
    const { glide, last } = watched();
    glide.moveTo(start);
    vi.advanceTimersByTime(3000);
    glide.moveTo(next);
    vi.advanceTimersByTime(1500);
    const between = last().lng;
    glide.moveTo(start);
    vi.advanceTimersByTime(20);
    expect(Math.abs(last().lng - between)).toBeLessThan(0.00005);
});

test.each([
    ["after a long silence", 16_000, next],
    ["over a long distance", 3000, { lng: 74.2, lat: 32.17 }],
])("the marker jumps %s, because nobody knows the way in between", (_reason, pause, target) => {
    const { glide, last } = watched();
    glide.moveTo(start);
    vi.advanceTimersByTime(pause);
    expect(glide.moveTo(target)).toBe(0);
    expect(last()).toMatchObject(target);
});

test("people who switched animations off see no movement in between", () => {
    const { glide, frames } = watched(new Glide(() => true));
    glide.moveTo(start);
    vi.advanceTimersByTime(3000);
    glide.moveTo(next);
    expect(frames).toHaveLength(2);
});

test("a trembling GPS of a standing rider does not turn the marker", () => {
    const { glide, last } = watched();
    glide.moveTo(start);
    vi.advanceTimersByTime(3000);
    glide.moveTo(next);
    vi.advanceTimersByTime(3000);
    glide.moveTo({ lng: next.lng, lat: next.lat + 0.00001 });
    vi.advanceTimersByTime(3000);
    expect(last().heading).toBeCloseTo(90, 0);
});
