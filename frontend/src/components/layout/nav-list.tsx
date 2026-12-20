import { NavLink } from "react-router";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { NAVIGATION } from "@/routes/navigation";
import type { Role } from "@/types/api";

export function NavList({ role, collapsed = false, onNavigate }: { role: Role; collapsed?: boolean; onNavigate?: () => void }) {
    return (
        <nav className="flex-1 space-y-5 overflow-x-hidden overflow-y-auto px-3 py-4" aria-label="Main">
            {NAVIGATION[role].map((section) => (
                <div key={section.title}>
                    <p className={cn(
                        "mb-1.5 px-2.5 text-[11px] font-medium text-sidebar-muted transition-opacity", collapsed && "opacity-0",
                    )}>
                        {section.title}
                    </p>
                    <ul className="space-y-0.5">
                        {section.items.map(({ to, label, icon: Icon, end }) => (
                            <li key={to}>
                                <Tooltip>
                                    <TooltipTrigger asChild>
                                        <NavLink
                                            to={to}
                                            end={end}
                                            onClick={onNavigate}
                                            // Not a function of isActive: the tooltip can only merge class names that are text.
                                            className={cn(
                                                "relative flex h-9 items-center gap-3 rounded-md px-2.5 text-sidebar-foreground transition-colors",
                                                "hover:bg-sidebar-accent/60 hover:text-white focus-visible:ring-2 focus-visible:ring-sidebar-primary focus-visible:outline-none",
                                                "aria-[current=page]:bg-sidebar-accent aria-[current=page]:font-medium aria-[current=page]:text-sidebar-accent-foreground",
                                                "aria-[current=page]:before:absolute aria-[current=page]:before:inset-y-2 aria-[current=page]:before:-left-3 aria-[current=page]:before:w-0.75 aria-[current=page]:before:rounded-r-full aria-[current=page]:before:bg-sidebar-primary",
                                            )}
                                        >
                                            <Icon className="size-4.5 shrink-0" aria-hidden="true" />
                                            <span className={cn("truncate transition-opacity", collapsed && "opacity-0")}>{label}</span>
                                        </NavLink>
                                    </TooltipTrigger>
                                    {collapsed ? <TooltipContent side="right">{label}</TooltipContent> : null}
                                </Tooltip>
                            </li>
                        ))}
                    </ul>
                </div>
            ))}
        </nav>
    );
}
