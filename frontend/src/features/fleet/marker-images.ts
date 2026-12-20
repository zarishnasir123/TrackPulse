import { LOOKS, type MarkerLook } from "./looks";

const BADGE_SIZE = 28;
const ARROW_SIZE = 46;
const SCALE = 2;

/** Outlines from Lucide (ISC licence), on a grid of 24. A symbol works where colours are hard to tell apart. */
const SYMBOLS: Record<MarkerLook, string> = {
    AVAILABLE: "M20 6 9 17l-5-5",
    RESERVED: "M12 5v7h5M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20",
    ASSIGNED: "M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M10 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8M16 11l2 2 4-4",
    PICKING_UP: "M11 21.700a2 2 0 0 0 2 0l7-4a2 2 0 0 0 1-1.700V8a2 2 0 0 0-1-1.700l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.700zM12 22V12M3.300 7l8.700 5 8.700-5",
    DELIVERING: "M10 15.800a3 3 0 0 0-1.800-1.800l-5.700-2.100a1 1 0 0 1 .1-1.800l17-7a1 1 0 0 1 1.300 1.300l-7 17a1 1 0 0 1-1.900 0z",
    RETURNING: "M3 12a9 9 0 1 0 9-9 9.700 9.700 0 0 0-6.700 2.700L3 8M3 3v5h5",
    PROBLEM: "M12 4v10M12 19v.5",
    OFFLINE: "M18 6 6 18M6 6l12 12",
    STALE: "M9.100 9a3 3 0 0 1 5.800 1c0 2-3 3-3 3M12 18v.2",
};

function draw(size: number, paint: (context: CanvasRenderingContext2D) => void): ImageData {
    const canvas = document.createElement("canvas");
    canvas.width = size * SCALE;
    canvas.height = size * SCALE;
    const context = canvas.getContext("2d")!;
    context.scale(SCALE, SCALE);
    context.translate(size / 2, size / 2);
    paint(context);
    return context.getImageData(0, 0, canvas.width, canvas.height);
}

function badge(look: MarkerLook) {
    return draw(BADGE_SIZE, (context) => {
        context.beginPath();
        context.arc(0, 0, 11, 0, 2 * Math.PI);
        context.fillStyle = LOOKS[look].color;
        context.fill();
        context.lineWidth = 2;
        context.strokeStyle = "#ffffff";
        context.stroke();
        context.scale(0.5, 0.5);
        context.translate(-12, -12);
        context.lineWidth = 3;
        context.lineCap = "round";
        context.lineJoin = "round";
        context.stroke(new Path2D(SYMBOLS[look]));
    });
}

/** Points to the direction of travel and turns around the badge. */
function arrow() {
    return draw(ARROW_SIZE, (context) => {
        context.beginPath();
        context.moveTo(0, -21);
        context.lineTo(6, -13);
        context.lineTo(-6, -13);
        context.closePath();
        context.fillStyle = "#14213a";
        context.strokeStyle = "#ffffff";
        context.lineWidth = 1.5;
        context.lineJoin = "round";
        context.stroke();
        context.fill();
    });
}

export const FLEET_IMAGES: Record<string, () => ImageData> = {
    "rider-arrow": arrow,
    ...Object.fromEntries((Object.keys(LOOKS) as MarkerLook[]).map((look) => [`rider-${look}`, () => badge(look)])),
};
