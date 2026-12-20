import { useSearchParams } from "react-router";

/** Keeps filters and the page number in the address, so that Back, reload and links work. */
export function useListFilters() {
    const [params, setParams] = useSearchParams();
    const page = Math.max(1, Math.floor(Number(params.get("page"))) || 1);

    const change = (changes: Record<string, string | number | null | undefined>) => {
        setParams((current) => {
            const next = new URLSearchParams(current);
            // Another filter starts at its first page.
            if (!("page" in changes)) {
                next.delete("page");
            }
            for (const [name, value] of Object.entries(changes)) {
                if (value === null || value === undefined || value === "" || (name === "page" && value === 1)) {
                    next.delete(name);
                } else {
                    next.set(name, String(value));
                }
            }
            return next;
        }, { replace: !("page" in changes) });
    };

    return { page, get: (name: string) => params.get(name) ?? "", change };
}
