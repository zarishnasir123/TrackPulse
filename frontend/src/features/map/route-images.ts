const SIZE = 20;
const SCALE = 2;

/** An arrowhead that points along the route. MapLibre turns it with the line. */
function arrowhead(color: string): ImageData {
    const canvas = document.createElement("canvas");
    canvas.width = SIZE * SCALE;
    canvas.height = SIZE * SCALE;
    const context = canvas.getContext("2d")!;
    context.scale(SCALE, SCALE);
    context.beginPath();
    context.moveTo(8, 6);
    context.lineTo(12, 10);
    context.lineTo(8, 14);
    context.lineWidth = 2;
    context.lineCap = "round";
    context.lineJoin = "round";
    context.strokeStyle = color;
    context.stroke();
    return context.getImageData(0, 0, canvas.width, canvas.height);
}

export const ROUTE_IMAGES: Record<string, () => ImageData> = {
    "route-arrow-standard": () => arrowhead("#ffffff"),
    "route-arrow-satellite": () => arrowhead("#04303a"),
    "route-arrow-dark": () => arrowhead("#04262a"),
};
