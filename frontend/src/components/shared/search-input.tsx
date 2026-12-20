import { Search, X } from "lucide-react";
import { useEffect, useEffectEvent, useState } from "react";

import { Input } from "@/components/ui/input";
import { useDebounced } from "@/hooks/use-debounced";
import { cn } from "@/lib/utils";

/** Reports the text once the user pauses, so that typing does not send a request per letter. */
export function SearchInput({ value, onSearch, label, placeholder, className }: {
    value: string;
    onSearch: (text: string) => void;
    label: string;
    placeholder?: string;
    className?: string;
}) {
    const [text, setText] = useState(value);
    const [previous, setPrevious] = useState(value);
    const [reported, setReported] = useState(value);
    if (value !== previous) {
        setPrevious(value);
        // Somebody else changed it, for example "Clear the filters". Our own report must not touch
        // the field, because the user may have typed on in the meantime.
        if (value !== reported) {
            setText(value);
        }
    }
    const settled = useDebounced(text.trim());
    const report = useEffectEvent((search: string) => {
        if (search !== value) {
            setReported(search);
            onSearch(search);
        }
    });
    useEffect(() => report(settled), [settled]);

    return (
        <div className={cn("relative w-full sm:w-64", className)}>
            <Search
                className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
            />
            <Input
                type="search"
                value={text}
                onChange={(event) => setText(event.target.value)}
                aria-label={label}
                placeholder={placeholder ?? label}
                maxLength={100}
                className="h-9 bg-card pr-8 pl-8 [&::-webkit-search-cancel-button]:hidden"
            />
            {text ? (
                <button
                    type="button"
                    onClick={() => setText("")}
                    aria-label="Clear search"
                    className="absolute top-1/2 right-1.5 -translate-y-1/2 rounded-sm p-1 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                >
                    <X className="size-3.5" />
                </button>
            ) : null}
        </div>
    );
}
