import { format, formatDistanceToNowStrict, isToday, isYesterday } from "date-fns";

export function formatExactTime(value: string | Date) {
    return format(new Date(value), "HH:mm:ss");
}

/** "Today, 14:05", "Yesterday, 09:30" or "12 Dec, 18:20". */
export function formatMoment(value: string | Date) {
    const date = new Date(value);
    const day = isToday(date) ? "Today" : isYesterday(date) ? "Yesterday" : format(date, "d MMM");
    return `${day}, ${format(date, "HH:mm")}`;
}

export function formatFullDate(value: string | Date) {
    return format(new Date(value), "d MMM yyyy, HH:mm");
}

export function formatAgo(value: string | Date) {
    const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000);
    return seconds < 5 ? "just now" : `${formatDistanceToNowStrict(new Date(value))} ago`;
}

/** "42 s", "19 min" or "1 h 5 min". */
export function formatDuration(seconds: number) {
    if (seconds < 60) {
        return `${Math.round(seconds)} s`;
    }
    const minutes = Math.round(seconds / 60);
    const hours = Math.floor(minutes / 60);
    if (hours === 0) {
        return `${minutes} min`;
    }
    return minutes % 60 === 0 ? `${hours} h` : `${hours} h ${minutes % 60} min`;
}

export function formatDistance(kilometres: number) {
    return kilometres < 1 ? `${Math.round(kilometres * 100) * 10} m` : `${kilometres.toFixed(1)} km`;
}

export function formatPercent(part: number, whole: number) {
    return whole === 0 ? "–" : `${((part / whole) * 100).toFixed(part === whole ? 0 : 1)}%`;
}

/** The average of a sum, or null if there is nothing to divide. */
export function average({ seconds, count }: { seconds: number; count: number }) {
    return count === 0 ? null : seconds / count;
}

/** "AK" for "ali_khan", "AL" for "ali". */
export function initials(name: string) {
    const parts = name.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    return (parts.length > 1 ? parts[0]!.charAt(0) + parts.at(-1)!.charAt(0) : name.slice(0, 2)).toUpperCase();
}

export function plural(count: number, one: string, many = `${one}s`) {
    return `${count.toLocaleString()} ${count === 1 ? one : many}`;
}
