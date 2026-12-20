import { Compass, RefreshCw, TriangleAlert } from "lucide-react";
import { isRouteErrorResponse, Link, useRouteError } from "react-router";

import { Button } from "@/components/ui/button";

import { EmptyState } from "./states";

export function NotFound() {
    return (
        <EmptyState
            page icon={Compass} title="There is nothing at this address" className="py-24"
            action={<Button asChild><Link to="/">Go to my overview</Link></Button>}
        >
            The page may have moved, or the link is incomplete.
        </EmptyState>
    );
}

/** Shown in place of a page that threw an error. The details are in the browser's console. */
export function PageCrash({ fullScreen = false }: { fullScreen?: boolean }) {
    const error = useRouteError();
    if (isRouteErrorResponse(error) && error.status === 404) {
        return <NotFound />;
    }
    const notLoaded = error instanceof TypeError && /dynamically imported module|importing a module/i.test(error.message);
    return (
        <div role="alert" className={fullScreen ? "flex min-h-dvh items-center justify-center" : undefined}>
            <EmptyState
                page
                icon={TriangleAlert}
                title={notLoaded ? "This page couldn't be downloaded" : "This page stopped working"}
                className="py-24"
                action={(
                    <div className="flex gap-2">
                        <Button onClick={() => window.location.reload()}><RefreshCw /> Reload</Button>
                        <Button variant="outline" onClick={() => window.location.assign("/")}>Go to my overview</Button>
                    </div>
                )}
            >
                {notLoaded ? "Check your connection and load it again." : "Your data is safe. Load the page again to continue."}
            </EmptyState>
        </div>
    );
}
