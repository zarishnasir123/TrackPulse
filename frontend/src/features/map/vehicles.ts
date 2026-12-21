import { Bike, Car, type LucideIcon, Truck } from "lucide-react";

import type { VehicleType } from "@/types/api";

/** The symbol of a rider's vehicle, the same on every map. */
export const VEHICLE_ICONS: Record<VehicleType, LucideIcon> = { BICYCLE: Bike, MOTORCYCLE: Bike, CAR: Car, "": Truck };
