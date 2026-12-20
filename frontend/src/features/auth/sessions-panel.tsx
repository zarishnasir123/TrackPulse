import { useMutation, useQuery } from "@tanstack/react-query";
import { Laptop, LogOut, Smartphone } from "lucide-react";
import { toast } from "sonner";

import { queryClient } from "@/app/query-client";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Panel } from "@/components/shared/page";
import { ErrorState, ListSkeleton } from "@/components/shared/states";
import { ToneBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { errorText, http } from "@/services/api-client";
import { keys } from "@/services/query-keys";
import type { AuthSession } from "@/types/api";
import { deviceName, isPhone } from "@/utils/device";
import { formatAgo, formatMoment } from "@/utils/format";

import { signOutEverywhere } from "./session";

export function SessionsPanel() {
    const sessions = useQuery({
        queryKey: keys.sessions,
        queryFn: async ({ signal }) => (await http.get<{ sessions: AuthSession[] }>("/api/auth/sessions/", { signal })).data.sessions,
    });
    const revoke = useMutation({
        mutationFn: (id: string) => http.delete(`/api/auth/sessions/${id}/`),
        onSuccess: () => toast.success("The device is signed out"),
        onError: (error) => toast.error("The device is still signed in", { description: errorText(error) }),
        onSettled: () => queryClient.invalidateQueries({ queryKey: keys.sessions }),
    });

    return (
        <Panel
            title="Signed-in devices"
            actions={(
                <ConfirmDialog
                    title="Sign out everywhere?" confirmLabel="Sign out everywhere" destructive
                    onConfirm={signOutEverywhere}
                    trigger={<Button variant="outline" size="sm"><LogOut /> Sign out everywhere</Button>}
                >
                    Every device has to sign in again, including this one. Running live maps and GPS reports stop.
                </ConfirmDialog>
            )}
        >
            {sessions.isPending ? <ListSkeleton rows={3} /> : null}
            {sessions.isError ? <ErrorState error={sessions.error} onRetry={() => sessions.refetch()} /> : null}
            <ul className="divide-y">
                {sessions.data?.map(({ id, device, created_at, last_refreshed_at, is_current }) => {
                    const Icon = isPhone(device) ? Smartphone : Laptop;
                    return (
                        <li key={id} className="flex items-center gap-3 px-4 py-3">
                            <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
                            <div className="min-w-0 flex-1">
                                <p className="truncate font-medium">{deviceName(device)}</p>
                                <p className="text-xs text-muted-foreground">
                                    Signed in {formatMoment(created_at)} · active {formatAgo(last_refreshed_at ?? created_at)}
                                </p>
                            </div>
                            {is_current ? <ToneBadge tone="success">This device</ToneBadge> : (
                                <Button variant="ghost" size="sm" disabled={revoke.isPending} onClick={() => revoke.mutate(id)}>Sign out</Button>
                            )}
                        </li>
                    );
                })}
            </ul>
        </Panel>
    );
}
