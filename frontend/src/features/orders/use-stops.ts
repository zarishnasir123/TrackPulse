import { useEffect, useRef, useState } from "react";
import { type UseFormReturn, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { boundsOf, type LngLat } from "@/features/map/geometry";
import type { DevicePosition } from "@/features/map/my-location";
import { type StopKind, STOPS } from "@/features/map/stops";
import { addressAt, canSearchPlaces, type PlaceMatch } from "@/features/places/api";
import { readDevicePosition } from "@/features/places/device-position";

import type { OrderFields, StopFields } from "./stops-form";

export type Method = "device" | "map" | "address";

export interface StopStatus {
    method: Method | null;
    busy: "position" | "address" | null;
    note: { tone: "info" | "warning"; text: string } | null;
}

const IDLE: StopStatus = { method: null, busy: null, note: null };
export const OTHER_STOP: Record<StopKind, StopKind> = { pickup: "dropoff", dropoff: "pickup" };

/** What the map should show next. A new number means: move there, even if it is the same place. */
export interface Camera {
    points: LngLat[];
    zoom: number;
    count: number;
}

/** The corners of a box around a circle on the earth. */
function around({ lng, lat }: LngLat, metres: number): LngLat[] {
    const north = metres / 111_195;
    const east = north / Math.cos((lat * Math.PI) / 180);
    return boundsOf([{ lng: lng - east, lat: lat - north }, { lng: lng + east, lat: lat + north }]).map(([x, y]) => ({ lng: x, lat: y }));
}

const ROUGH_POSITION_M = 200;

/**
 * Pickup and drop-off of a new order: three ways to choose each of them, and a confirmation.
 *
 * Until it is confirmed, a stop is a draft that the customer can move. A confirmed one changes only
 * after "Change", so neither a click on the map nor a late answer can replace it.
 */
export function useStops(form: UseFormReturn<OrderFields>) {
    const [pickup, dropoff] = useWatch({ control: form.control, name: ["pickup", "dropoff"] });
    const [active, setActive] = useState<StopKind>("pickup");
    const [status, setStatus] = useState<Record<StopKind, StopStatus>>({ pickup: IDLE, dropoff: IDLE });
    const [device, setDevice] = useState<DevicePosition | null>(null);
    const [locating, setLocating] = useState(false);
    const [camera, setCamera] = useState<Camera | null>(null);
    /** Grows whenever the customer wants to click on the map. */
    const [pointing, setPointing] = useState(0);
    /** The running question for each stop. A newer one, or the customer's own text, makes it useless. */
    const questions = useRef<Partial<Record<StopKind, AbortController>>>({});
    /** Addresses that the customer has written. A pin that is moved may not replace them. */
    const typed = useRef<Partial<Record<StopKind, boolean>>>({});

    useEffect(() => () => Object.values(questions.current).forEach((question) => question.abort()), []);

    const update = (kind: StopKind, changes: Partial<StopStatus>) =>
        setStatus((current) => ({ ...current, [kind]: { ...current[kind], ...changes } }));
    const put = (kind: StopKind, changes: Partial<StopFields>) => {
        form.setValue(kind, { ...form.getValues(kind), confirmed: false, ...changes }, { shouldDirty: true });
        form.clearErrors(`${kind}.address`);
    };
    const look = (points: LngLat[], zoom = 15.5) => setCamera((current) => ({ points, zoom, count: (current?.count ?? 0) + 1 }));
    const lookAtDevice = (position: DevicePosition) =>
        look(position.accuracy > ROUGH_POSITION_M ? around(position, position.accuracy) : [position], 16.5);
    const ask = (kind: StopKind) => {
        questions.current[kind]?.abort();
        const question = new AbortController();
        questions.current[kind] = question;
        return question.signal;
    };
    /** Both stops, or the only one there is. */
    const lookAtStops = () => {
        const points = [form.getValues("pickup.point"), form.getValues("dropoff.point")].filter((point) => point !== null);
        if (points.length > 0) {
            look(points);
        }
    };

    /** Put the pin somewhere and find out what is there. Without an answer the customer describes it. */
    const place = async (kind: StopKind, point: LngLat, accuracy: number | null = null) => {
        const signal = ask(kind);
        const keepsText = typed.current[kind] && form.getValues(kind).address.trim() !== "";
        put(kind, { point: { lng: point.lng, lat: point.lat }, accuracy, ...(keepsText ? {} : { address: "" }) });
        if (keepsText) {
            update(kind, { busy: null, note: { tone: "info", text: "The pin has moved. Check that your address still fits." } });
            return;
        }
        if (!canSearchPlaces) {
            update(kind, { busy: null, note: { tone: "info", text: "Describe the place, so that the rider finds it." } });
            return;
        }
        update(kind, { busy: "address", note: null });
        const found = await addressAt(point, signal).catch(() => "no answer" as const);
        if (signal.aborted) {
            return;
        }
        if (found === null || found === "no answer") {
            const text = found === null ? "No address is known here." : "The address search doesn't answer.";
            update(kind, { busy: null, note: { tone: "warning", text: `${text} Please describe the place yourself.` } });
            return;
        }
        put(kind, { address: found.text });
        update(kind, {
            busy: null,
            note: found.rough
                ? { tone: "warning", text: "Only the area is known. Add the street, a building or a shop." }
                : { tone: "info", text: "Check the address. A floor or the name of a shop helps the rider." },
        });
    };

    const takeDevicePosition = async (kind: StopKind) => {
        const signal = ask(kind);
        setActive(kind);
        update(kind, { method: "device", busy: "position", note: null });
        try {
            const position = await readDevicePosition();
            if (signal.aborted) {
                return;
            }
            // This is another place now, so its address is looked up even if one was written before.
            typed.current[kind] = false;
            setDevice(position);
            lookAtDevice(position);
            await place(kind, position, position.accuracy);
        } catch (error) {
            if (!signal.aborted) {
                const reason = error instanceof Error ? error.message : "Your location can't be read.";
                update(kind, { busy: null, note: { tone: "warning", text: `${reason} Choose the place on the map or enter the address instead.` } });
            }
        }
    };

    return {
        stops: { pickup, dropoff },
        status,
        active,
        device,
        locating,
        camera,
        pointing,
        lookAtStops,

        choose(kind: StopKind, method: Method) {
            if (method === "device") {
                void takeDevicePosition(kind);
                return;
            }
            ask(kind);
            setActive(kind);
            update(kind, { method, busy: null, note: null });
            if (method === "map") {
                setPointing((count) => count + 1);
            }
        },

        activate: setActive,

        /** A click on the map, or a pin that was dragged. */
        movePin(kind: StopKind, point: LngLat) {
            if (form.getValues(kind).confirmed) {
                toast.info(`The ${STOPS[kind].label.toLowerCase()} is confirmed`, { description: "Press “Change” if you want to move it." });
                return;
            }
            const isFirst = form.getValues(kind).point === null;
            setActive(kind);
            update(kind, { method: "map" });
            void place(kind, point);
            if (isFirst && form.getValues(OTHER_STOP[kind]).point) {
                lookAtStops();
            }
        },

        type(kind: StopKind, address: string) {
            ask(kind);
            const { point, accuracy } = form.getValues(kind);
            // An empty field is a new start. Otherwise an old pin could stay unnoticed.
            put(kind, address.trim() ? { address, point, accuracy } : { address, point: null, accuracy: null });
            typed.current[kind] = address.trim() !== "";
            update(kind, { busy: null, note: null });
        },

        choosePlace(kind: StopKind, { address, lng, lat }: PlaceMatch) {
            ask(kind);
            put(kind, { address, point: { lng, lat }, accuracy: null });
            typed.current[kind] = false;
            update(kind, { busy: null, note: { tone: "info", text: "Drag the pin if the entrance is somewhere else." } });
            if (form.getValues(OTHER_STOP[kind]).point) {
                lookAtStops();
            } else {
                look([{ lng, lat }], 16);
            }
        },

        confirm(kind: StopKind) {
            const { address, point } = form.getValues(kind);
            if (!point || !address.trim()) {
                form.setError(`${kind}.address`, { message: point ? "Describe the place first." : "Choose the place first." }, { shouldFocus: true });
                return;
            }
            ask(kind);
            put(kind, { address: address.trim(), confirmed: true });
            update(kind, { busy: null, note: null });
            if (!form.getValues(OTHER_STOP[kind]).confirmed) {
                setActive(OTHER_STOP[kind]);
            }
            lookAtStops();
        },

        change(kind: StopKind) {
            put(kind, {});
            setActive(kind);
            const { point } = form.getValues(kind);
            if (point) {
                look([point], 16.5);
            }
        },

        /** Only shows the customer where they are. It chooses neither pickup nor drop-off. */
        async showDevice() {
            setLocating(true);
            try {
                const position = await readDevicePosition();
                setDevice(position);
                lookAtDevice(position);
            } catch (error) {
                toast.error("Your location is not available", { description: error instanceof Error ? error.message : undefined });
            } finally {
                setLocating(false);
            }
        },
    };
}

export type Stops = ReturnType<typeof useStops>;
