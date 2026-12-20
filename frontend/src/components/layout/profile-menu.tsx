import { LogOut, Monitor, Moon, Sun, UserRound } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
    DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem,
    DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { signOut, useSession } from "@/features/auth/session";
import { ROLE_LABELS } from "@/routes/navigation";
import { errorText } from "@/services/api-client";
import { setTheme, type ThemeChoice, useUi } from "@/stores/ui-store";
import { initials } from "@/utils/format";

const THEMES = [
    { value: "light", label: "Light", icon: Sun },
    { value: "dark", label: "Dark", icon: Moon },
    { value: "system", label: "Like my device", icon: Monitor },
] as const;

export function ProfileMenu() {
    const user = useSession((state) => state.user!);
    const theme = useUi((state) => state.theme);
    const navigate = useNavigate();
    const [leaving, setLeaving] = useState(false);

    const leave = async () => {
        setLeaving(true);
        try {
            await signOut();
        } catch (error) {
            toast.error("You are still signed in", { description: errorText(error) });
            setLeaving(false);
        }
    };

    return (
        <DropdownMenu>
            <DropdownMenuTrigger
                className="ml-1 rounded-full focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:outline-none"
                aria-label={`${initials(user.username)}, account of ${user.username}`}
            >
                <Avatar className="size-8">
                    <AvatarFallback className="bg-primary text-xs font-semibold text-primary-foreground">
                        {initials(user.username)}
                    </AvatarFallback>
                </Avatar>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-60">
                <DropdownMenuLabel className="font-normal">
                    <p className="truncate font-medium">{user.username}</p>
                    <p className="truncate text-xs text-muted-foreground">{ROLE_LABELS[user.role]} · {user.email}</p>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem onSelect={() => void navigate("/profile")}><UserRound /> Profile and security</DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">Appearance</DropdownMenuLabel>
                <DropdownMenuRadioGroup value={theme} onValueChange={(value) => setTheme(value as ThemeChoice)}>
                    {THEMES.map(({ value, label, icon: Icon }) => (
                        <DropdownMenuRadioItem key={value} value={value} onSelect={(event) => event.preventDefault()}>
                            <Icon className="size-4 text-muted-foreground" /> {label}
                        </DropdownMenuRadioItem>
                    ))}
                </DropdownMenuRadioGroup>
                <DropdownMenuSeparator />
                <DropdownMenuItem disabled={leaving} onSelect={(event) => { event.preventDefault(); void leave(); }}>
                    <LogOut /> {leaving ? "Signing out" : "Sign out"}
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}
