import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

/** Join class names. A later Tailwind class wins over an earlier one for the same property. */
export function cn(...inputs: ClassValue[]) {
    return twMerge(clsx(inputs));
}
