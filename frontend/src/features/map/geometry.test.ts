import { boundsOf, MeasuredRoute, type Position } from "./geometry";

// East along a street, then north. One thousandth of a degree north is about 111 metres.
const corner: Position[] = [[74.19, 32.17], [74.2, 32.17], [74.2, 32.18]];

test("a route knows its length and the place after any distance", () => {
    const route = new MeasuredRoute(corner);
    expect(route.totalKm).toBeCloseTo(0.941 + 1.112, 2);
    expect(route.at(0)).toEqual({ lng: 74.19, lat: 32.17 });
    expect(route.at(route.totalKm)).toEqual({ lng: 74.2, lat: 32.18 });
    expect(route.at(route.totalKm + 5)).toEqual({ lng: 74.2, lat: 32.18 });
    const beforeCorner = route.at(0.5);
    expect(beforeCorner.lat).toBe(32.17);
    expect(beforeCorner.lng).toBeCloseTo(74.1953, 3);
});

test("a rider next to the road is found on it, with the distance to it", () => {
    const route = new MeasuredRoute(corner);
    const beside = route.locate({ lng: 74.201, lat: 32.175 });
    expect(beside.km).toBeCloseTo(0.941 + 0.556, 2);
    expect(beside.offKm).toBeCloseTo(0.094, 2);
    expect(route.locate({ lng: 74.19, lat: 32.17 })).toEqual({ km: 0, offKm: 0 });
});

test("points that are the same do not break a route", () => {
    const route = new MeasuredRoute([[74.19, 32.17], [74.19, 32.17]]);
    expect(route.totalKm).toBe(0);
    expect(route.at(0)).toEqual({ lng: 74.19, lat: 32.17 });
    expect(route.locate({ lng: 74.19, lat: 32.17 }).km).toBe(0);
});

test("the bounds contain every point", () => {
    expect(boundsOf([{ lng: 2, lat: 5 }, { lng: -1, lat: 7 }])).toEqual([[-1, 5], [2, 7]]);
});
