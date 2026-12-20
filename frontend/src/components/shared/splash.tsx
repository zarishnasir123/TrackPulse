import { LogoMark } from "./logo";

export function Splash() {
    return (
        <div className="flex min-h-dvh items-center justify-center" role="status" aria-label="Loading TrackPulse">
            <LogoMark className="h-12 w-11 animate-pulse" />
        </div>
    );
}
