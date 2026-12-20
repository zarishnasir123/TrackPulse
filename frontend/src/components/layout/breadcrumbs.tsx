import { Fragment, useEffect } from "react";
import { Link, useMatches } from "react-router";

import {
    Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";

export interface RouteHandle {
    title: string | ((params: Record<string, string | undefined>) => string);
}

/** Built from the titles of the matched routes, so a new page only has to name itself. */
export function Breadcrumbs() {
    const crumbs = useMatches().flatMap(({ id, pathname, params, handle }) => {
        const title = (handle as RouteHandle | undefined)?.title;
        return title ? [{ id, to: pathname, title: typeof title === "function" ? title(params) : title }] : [];
    });
    const current = crumbs.at(-1)?.title;

    useEffect(() => {
        document.title = current ? `${current} · TrackPulse` : "TrackPulse";
    }, [current]);

    return (
        <Breadcrumb className="min-w-0">
            <BreadcrumbList className="flex-nowrap">
                {crumbs.map(({ id, to, title }, index) => (
                    <Fragment key={id}>
                        {index > 0 ? <BreadcrumbSeparator className="hidden sm:block" /> : null}
                        <BreadcrumbItem className={index < crumbs.length - 1 ? "hidden sm:inline-flex" : "min-w-0"}>
                            {index === crumbs.length - 1 ? (
                                <BreadcrumbPage className="truncate font-medium">{title}</BreadcrumbPage>
                            ) : (
                                <BreadcrumbLink asChild><Link to={to}>{title}</Link></BreadcrumbLink>
                            )}
                        </BreadcrumbItem>
                    </Fragment>
                ))}
            </BreadcrumbList>
        </Breadcrumb>
    );
}
