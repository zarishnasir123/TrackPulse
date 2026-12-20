import { useEffect, useState } from "react";

/** Follow a value, but only after it has not changed for a moment. */
export function useDebounced<T>(value: T, delayMs = 350) {
    const [settled, setSettled] = useState(value);
    useEffect(() => {
        const timer = setTimeout(() => setSettled(value), delayMs);
        return () => clearTimeout(timer);
    }, [value, delayMs]);
    return settled;
}
