import { Check, Layers, LoaderCircle, TriangleAlert } from "lucide-react";
import { RadioGroup } from "radix-ui";

import darkPreview from "@/assets/map-previews/dark.jpg";
import satellitePreview from "@/assets/map-previews/satellite.jpg";
import standardPreview from "@/assets/map-previews/standard.jpg";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

import { mapButton } from "./map-button";
import { useShownMapStyle } from "./map-look";
import { chooseMapStyle, isConfigured, MAP_STYLE_NAMES, MAP_STYLES, type MapStyle, styleInUse, useMapStyle } from "./map-styles";

/** Real sections of the three maps, all of the same part of Gujranwala. */
const PREVIEWS: Record<MapStyle, string> = { standard: standardPreview, satellite: satellitePreview, dark: darkPreview };

/** Opens next to the map's other buttons. The choice counts for every map of the app. */
export function MapStylePicker() {
    const inUse = useMapStyle(styleInUse);
    const broken = useMapStyle((state) => state.broken);
    const loading = useShownMapStyle() !== inUse;
    return (
        <Popover>
            <PopoverTrigger type="button" aria-label={`Map type: ${MAP_STYLES[inUse].label}`} title="Map type" className={mapButton()}>
                {loading ? <LoaderCircle className="size-4.5 animate-spin" aria-hidden="true" /> : <Layers className="size-4.5" aria-hidden="true" />}
            </PopoverTrigger>
            <PopoverContent side="left" align="start" sideOffset={10} collisionPadding={12} className="w-auto p-3" aria-label="Map type">
                <p id="map-type" className="mb-2.5 text-xs font-semibold">Map type</p>
                <RadioGroup.Root
                    aria-labelledby="map-type" orientation="horizontal" value={inUse} onValueChange={(name) => chooseMapStyle(name as MapStyle)}
                    className="grid grid-cols-3 items-start gap-2.5"
                >
                    {MAP_STYLE_NAMES.map((name) => {
                        const missing = !isConfigured(name);
                        const note = missing ? "Not set up" : broken[name] ? "Not available" : null;
                        return (
                            <RadioGroup.Item
                                key={name} value={name} disabled={missing} title={note ?? undefined}
                                className="group w-20 rounded-lg text-center outline-none disabled:cursor-not-allowed disabled:opacity-50 sm:w-24"
                            >
                                <span className="relative block overflow-hidden rounded-lg border-2 border-border transition-[border-color,box-shadow] group-hover:border-primary/50 group-focus-visible:ring-[3px] group-focus-visible:ring-ring/60 group-data-[state=checked]:border-primary group-data-[state=checked]:shadow-md">
                                    <img src={PREVIEWS[name]} alt="" width={176} height={132} className="block aspect-[4/3] w-full object-cover" draggable={false} />
                                    <RadioGroup.Indicator className="absolute top-1 right-1 flex size-5 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm duration-150 animate-in fade-in-0 zoom-in-75">
                                        <Check className="size-3.5" strokeWidth={3} aria-hidden="true" />
                                    </RadioGroup.Indicator>
                                </span>
                                <span className="mt-1.5 flex items-center justify-center gap-1 text-xs font-medium text-muted-foreground group-data-[state=checked]:font-semibold group-data-[state=checked]:text-foreground">
                                    {note && !missing ? <TriangleAlert className="size-3 text-warning" aria-hidden="true" /> : null}
                                    {MAP_STYLES[name].label}
                                </span>
                                {note ? <span className="block text-[10px] text-muted-foreground">{note}</span> : null}
                            </RadioGroup.Item>
                        );
                    })}
                </RadioGroup.Root>
                <p className="mt-2.5 max-w-64 text-[10px] text-muted-foreground sm:max-w-none [&_a]:underline [&_a]:underline-offset-2 [&_a:hover]:text-foreground">
                    Previews © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>
                    {" and "}<a href="https://s2maps.eu" target="_blank" rel="noreferrer">Sentinel-2 cloudless 2016 by EOX</a>
                </p>
            </PopoverContent>
        </Popover>
    );
}
