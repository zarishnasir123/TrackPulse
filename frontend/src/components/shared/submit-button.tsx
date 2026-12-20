import { LoaderCircle } from "lucide-react";
import type { ComponentProps } from "react";

import { Button } from "@/components/ui/button";

/** Shows that something is on its way and prevents sending it twice. */
export function SubmitButton({ busy, children, disabled, ...props }: ComponentProps<typeof Button> & { busy: boolean }) {
    return (
        <Button type="submit" {...props} disabled={busy || disabled} aria-busy={busy}>
            {busy ? <LoaderCircle className="animate-spin" /> : null}
            {children}
        </Button>
    );
}
