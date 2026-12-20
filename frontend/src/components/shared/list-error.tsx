import { ListX } from "lucide-react";

import { Button } from "@/components/ui/button";
import { toApiError } from "@/services/api-client";

import { EmptyState, ErrorState } from "./states";

/** A list can become shorter than the page in the address. That is no failure, only an old link. */
export function ListError({ error, onRetry, onFirstPage }: { error: unknown; onRetry: () => void; onFirstPage: () => void }) {
    if (toApiError(error).fields.page) {
        return (
            <EmptyState
                icon={ListX} title="This page does not exist any more"
                action={<Button variant="outline" size="sm" onClick={onFirstPage}>Go to the first page</Button>}
            />
        );
    }
    return <ErrorState error={error} onRetry={onRetry} />;
}
