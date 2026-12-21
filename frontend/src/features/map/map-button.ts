import { cn } from "@/lib/utils";

/** One size and one look for every button that lies on a map. */
export function mapButton(pressed = false) {
    return cn(
        "flex size-9 shrink-0 items-center justify-center bg-card text-foreground transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset disabled:opacity-60 data-[state=open]:bg-accent data-[state=open]:text-accent-foreground pointer-coarse:size-11",
        pressed && "bg-primary text-primary-foreground hover:bg-primary/90 focus-visible:bg-primary/90",
    );
}
