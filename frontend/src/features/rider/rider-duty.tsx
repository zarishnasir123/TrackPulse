import { useEffect, useEffectEvent, useRef } from "react";
import { toast } from "sonner";

import { nextStop } from "@/features/delivery/status";
import { stopsOf, toLngLat } from "@/features/map/geometry";
import type { DeliveryStatus, RiderDelivery } from "@/types/api";

import { useActiveDelivery, useRider } from "./api";
import { resumeGps, setDriveJob } from "./gps/gps";
import { OfferSheet } from "./offer-sheet";

/** In these states a rider is on the road. In all others they stand at a stop or wait. */
const DRIVING: ReadonlySet<DeliveryStatus> = new Set(["EN_ROUTE_TO_PICKUP", "IN_TRANSIT", "RETURNING"]);
/** From these states the rider's own next step ends the delivery. */
const LAST_STEPS: ReadonlySet<DeliveryStatus> = new Set(["ARRIVED_AT_DROPOFF", "RETURNING"]);

function jobOf(delivery: RiderDelivery | null | undefined) {
    const stop = delivery && DRIVING.has(delivery.status) ? nextStop(delivery.status) : null;
    return delivery && stop ? { key: `${delivery.id}-${delivery.status}`, target: stopsOf(delivery)[stop] } : null;
}

/** What has to work on every page while a rider is signed in: GPS, and offers that wait only for seconds. */
export default function RiderDuty() {
    const { data: rider } = useRider();
    const { data: delivery } = useActiveDelivery();
    const known = useRef<RiderDelivery | null>(null);

    const resume = useEffectEvent(() => {
        const last = rider?.latest_location;
        void resumeGps(last ? toLngLat(last.latitude, last.longitude) : null).catch(() => {});
    });
    const online = rider?.is_online ?? false;
    useEffect(() => {
        if (online) {
            resume();
        }
    }, [online]);

    const job = jobOf(delivery);
    const changeJob = useEffectEvent(() => setDriveJob(job));
    useEffect(() => changeJob(), [job?.key]);

    useEffect(() => {
        if (delivery === undefined) {
            return;
        }
        const before = known.current;
        known.current = delivery;
        if (before && !delivery && !LAST_STEPS.has(before.status)) {
            toast.warning(`Order #${before.order_id} is no longer yours`, {
                description: "It was cancelled or given to another rider.", duration: 10_000,
            });
        }
    }, [delivery]);

    return <OfferSheet enabled={online && delivery === null} />;
}
