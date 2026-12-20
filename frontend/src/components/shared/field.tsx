import { Eye, EyeOff } from "lucide-react";
import { type ComponentProps, type ReactNode, useId, useState } from "react";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

interface FieldControl {
    id: string;
    "aria-invalid": boolean;
    "aria-describedby": string | undefined;
}

/** Connects a form control with its label, hint and error, also for screen readers. */
export function Field({ label, error, hint, optional = false, children, className }: {
    label: string;
    error?: string;
    hint?: ReactNode;
    optional?: boolean;
    children: (control: FieldControl) => ReactNode;
    className?: string;
}) {
    const id = useId();
    return (
        <div className={cn("space-y-1.5", className)}>
            <Label htmlFor={id}>
                {label}
                {optional ? <span className="font-normal text-muted-foreground">(optional)</span> : null}
            </Label>
            {children({ id, "aria-invalid": Boolean(error), "aria-describedby": error || hint ? `${id}-note` : undefined })}
            {error ? (
                <p id={`${id}-note`} role="alert" className="text-xs text-danger">{error}</p>
            ) : hint ? (
                <p id={`${id}-note`} className="text-xs text-muted-foreground">{hint}</p>
            ) : null}
        </div>
    );
}

export function PasswordInput({ className, ...props }: ComponentProps<"input">) {
    const [visible, setVisible] = useState(false);
    return (
        <div className="relative">
            <Input {...props} type={visible ? "text" : "password"} className={cn("pr-10", className)} />
            <button
                type="button"
                onClick={() => setVisible(!visible)}
                aria-label={visible ? "Hide password" : "Show password"}
                aria-pressed={visible}
                className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-md text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
                {visible ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
            </button>
        </div>
    );
}
