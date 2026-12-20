import { Monitor, Moon, Sun } from "lucide-react";
import { lazy, Suspense } from "react";

import { Fact, Page, Panel } from "@/components/shared/page";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { ROLE_LABELS } from "@/routes/navigation";
import { setTheme, useUi } from "@/stores/ui-store";

import { PasswordPanel } from "./password-panel";
import { useSession } from "./session";
import { SessionsPanel } from "./sessions-panel";

const VehiclePanel = lazy(() => import("@/features/rider/vehicle-panel").then((module) => ({ default: module.VehiclePanel })));

const THEMES = [
    { value: "light", label: "Light", icon: Sun },
    { value: "dark", label: "Dark", icon: Moon },
    { value: "system", label: "Like my device", icon: Monitor },
] as const;

export function Component() {
    const user = useSession((state) => state.user!);
    const theme = useUi((state) => state.theme);

    return (
        <Page title="Profile" description="Your account, its password and the devices that use it." className="max-w-5xl">
            <div className="grid items-start gap-5 lg:grid-cols-2">
                <div className="space-y-5">
                    <Panel title="Account" bodyClassName="p-4">
                        <dl className="grid grid-cols-2 gap-4">
                            <Fact label="Username">{user.username}</Fact>
                            <Fact label="Role">{ROLE_LABELS[user.role]}</Fact>
                            <Fact label="Email" className="col-span-2">{user.email}</Fact>
                        </dl>
                    </Panel>
                    {user.role === "RIDER" ? <Suspense fallback={<Skeleton className="h-40 rounded-lg" />}><VehiclePanel /></Suspense> : null}
                    <Panel title="Appearance" bodyClassName="p-4">
                        <div className="grid grid-cols-3 gap-2" role="group" aria-label="Appearance">
                            {THEMES.map(({ value, label, icon: Icon }) => (
                                <Button
                                    key={value} variant="outline" aria-pressed={theme === value} onClick={() => setTheme(value)}
                                    className={cn("h-auto flex-col gap-1.5 py-3 whitespace-normal", theme === value && "border-primary bg-accent text-accent-foreground dark:border-primary dark:bg-accent")}
                                >
                                    <Icon /> {label}
                                </Button>
                            ))}
                        </div>
                    </Panel>
                    <PasswordPanel />
                </div>
                <SessionsPanel />
            </div>
        </Page>
    );
}
