import { useQuery } from "@tanstack/react-query";
import { LoaderCircle, MapPin } from "lucide-react";
import { type ComponentProps, useId, useState } from "react";

import { Input } from "@/components/ui/input";
import { useDebounced } from "@/hooks/use-debounced";
import { cn } from "@/lib/utils";

import { canSearchPlaces, type PlaceMatch, searchPlaces } from "./api";

const SHORTEST_SEARCH = 3;

type InputProps = Omit<ComponentProps<typeof Input>, "value" | "onChange" | "onSelect">;

/** A text field that suggests places. The text can still be anything, such as a floor or a shop name. */
export function PlaceInput({ value, onText, onPlace, hasPlace = false, className, ...props }: InputProps & {
    value: string;
    onText: (text: string) => void;
    onPlace: (place: PlaceMatch) => void;
    /** The place is known already and only gets a better description, so it does not matter if nothing is found. */
    hasPlace?: boolean;
}) {
    const listId = useId();
    const [open, setOpen] = useState(false);
    const [marked, setMarked] = useState(0);
    const text = useDebounced(value.trim(), 400);
    const wanted = canSearchPlaces && open && text.length >= SHORTEST_SEARCH;
    const search = useQuery({
        queryKey: ["places", text.toLowerCase()],
        queryFn: ({ signal }) => searchPlaces(text, signal),
        enabled: wanted,
        staleTime: Infinity,
        retry: false,
    });
    const matches = search.data ?? [];
    const nothing = search.isError || matches.length === 0;
    const visible = wanted && !search.isPending && !(nothing && hasPlace);

    const choose = (place: PlaceMatch) => {
        onPlace(place);
        setOpen(false);
    };

    return (
        <div className="relative" onBlur={(event) => event.currentTarget.contains(event.relatedTarget) || setOpen(false)}>
            <Input
                {...props}
                value={value}
                role="combobox"
                autoComplete="off"
                aria-expanded={visible}
                aria-controls={listId}
                aria-autocomplete="list"
                aria-activedescendant={visible && matches[marked] ? `${listId}-${marked}` : undefined}
                className={cn("pr-9", className)}
                onFocus={(event) => {
                    props.onFocus?.(event);
                    setOpen(true);
                }}
                onChange={(event) => {
                    onText(event.target.value);
                    setOpen(true);
                    setMarked(0);
                }}
                onKeyDown={(event) => {
                    if (event.key === "Escape") {
                        setOpen(false);
                    } else if (visible && matches.length > 0 && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
                        event.preventDefault();
                        setMarked((marked + (event.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length);
                    } else if (event.key === "Enter" && visible && matches[marked]) {
                        event.preventDefault();
                        choose(matches[marked]);
                    }
                }}
            />
            {wanted && search.isFetching ? (
                <LoaderCircle className="absolute top-2.5 right-3 size-4 animate-spin text-muted-foreground" aria-hidden="true" />
            ) : null}
            {visible ? (
                <div className="absolute inset-x-0 top-full z-30 mt-1 overflow-hidden rounded-md border bg-popover shadow-md">
                    <ul id={listId} role="listbox" aria-label="Suggested places" className="max-h-72 overflow-y-auto py-1">
                        {matches.map((place, index) => (
                            <li
                                key={place.id}
                                id={`${listId}-${index}`}
                                role="option"
                                aria-selected={index === marked}
                                // The field must keep the focus, or the list would close before the click arrives.
                                onMouseDown={(event) => event.preventDefault()}
                                onMouseEnter={() => setMarked(index)}
                                onClick={() => choose(place)}
                                className={cn("flex cursor-pointer items-start gap-2.5 px-3 py-2", index === marked && "bg-accent text-accent-foreground")}
                            >
                                <MapPin className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                                <span className="min-w-0">
                                    <span className="block truncate font-medium">{place.title}</span>
                                    {place.detail ? <span className="block truncate text-xs text-muted-foreground">{place.detail}</span> : null}
                                </span>
                            </li>
                        ))}
                    </ul>
                    {nothing ? (
                        <p role="status" className="px-3 pb-3 text-muted-foreground">
                            {search.isError ? "The address search doesn't answer." : "No place with this name in the service area."}
                            {" "}Click on the map to choose the place.
                        </p>
                    ) : null}
                    <p className="border-t px-3 py-1.5 text-[11px] text-muted-foreground">Search by Photon, data © OpenStreetMap contributors</p>
                </div>
            ) : null}
        </div>
    );
}
