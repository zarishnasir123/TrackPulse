import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** A filter with two or three choices that are all visible. */
export function Segmented<Value extends string>({ label, value, options, onChange }: {
    label: string;
    value: Value;
    options: { value: Value; label: ReactNode }[];
    onChange: (value: Value) => void;
}) {
    return (
        <div role="group" aria-label={label} className="inline-flex h-9 items-center rounded-lg bg-muted p-[3px]">
            {options.map((option) => (
                <button
                    key={option.value}
                    type="button"
                    aria-pressed={option.value === value}
                    onClick={() => onChange(option.value)}
                    className={cn(
                        "inline-flex h-full items-center rounded-md px-2.5 text-sm font-medium whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                        option.value === value && "bg-card text-foreground shadow-sm",
                    )}
                >
                    {option.label}
                </button>
            ))}
        </div>
    );
}
