import { KeyRound } from "lucide-react";
import { useState } from "react";

import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { useNow } from "@/hooks/use-now";
import { errorText } from "@/services/api-client";
import type { HandoverCode as Code } from "@/types/api";

import { requestHandoverCode } from "./api";

function Countdown({ until }: { until: string }) {
    const seconds = Math.max(0, Math.ceil((Date.parse(until) - useNow()) / 1000));
    if (seconds === 0) {
        return <p className="text-xs font-medium text-danger">This code has expired. Get a new one.</p>;
    }
    return (
        <p className="text-xs text-muted-foreground tabular-nums">
            Valid for {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")} minutes
        </p>
    );
}

/** The code proves that the right person got the parcel. It lives only here and is gone with the page. */
export function HandoverCode({ deliveryId }: { deliveryId: number }) {
    const [code, setCode] = useState<Code | null>(null);
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);

    const request = async () => {
        setBusy(true);
        setProblem(null);
        try {
            setCode(await requestHandoverCode(deliveryId));
        } catch (error) {
            setProblem(errorText(error));
        } finally {
            setBusy(false);
        }
    };

    return (
        <section className="rounded-lg border border-primary/30 bg-accent/50 p-4" aria-label="Handover code">
            <div className="flex items-start gap-3">
                <KeyRound className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                    <h3 className="font-semibold">Handover code</h3>
                    <p className="text-muted-foreground">Tell it to the rider when you have the parcel in your hands, not earlier.</p>
                </div>
            </div>
            {code ? (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border bg-card px-4 py-3" aria-live="polite">
                    <p className="font-display text-3xl font-bold tracking-[0.2em] tabular-nums" aria-label={code.otp.split("").join(" ")}>
                        {code.otp.slice(0, 3)} {code.otp.slice(3)}
                    </p>
                    <Countdown until={code.expires_at} />
                </div>
            ) : null}
            {problem ? <Notice tone="danger" className="mt-3">{problem}</Notice> : null}
            <SubmitButton type="button" busy={busy} variant={code ? "outline" : "default"} className="mt-3 w-full" onClick={() => void request()}>
                {code ? "Get a new code" : "Show my code"}
            </SubmitButton>
        </section>
    );
}
