import { LoaderCircle } from "lucide-react";
import { type ReactNode, useId, useState } from "react";

import {
    AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
    AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { errorText } from "@/services/api-client";

interface ReasonField {
    label: string;
    maxLength: number;
    required?: boolean;
}

/** Asks before an action that cannot be undone, with a reason if the API wants one. */
export function ConfirmDialog({ trigger, title, children, confirmLabel, destructive = false, reason, onConfirm }: {
    trigger: ReactNode;
    title: string;
    children: ReactNode;
    confirmLabel: string;
    destructive?: boolean;
    reason?: ReasonField;
    onConfirm: (reason: string) => Promise<unknown>;
}) {
    const id = useId();
    const [open, setOpen] = useState(false);
    const [text, setText] = useState("");
    const [problem, setProblem] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const change = (next: boolean) => {
        if (!busy) {
            setOpen(next);
            setText("");
            setProblem(null);
        }
    };
    const confirm = async () => {
        if (reason?.required && !text.trim()) {
            setProblem("Write down a reason first.");
            return;
        }
        setBusy(true);
        setProblem(null);
        try {
            await onConfirm(text.trim());
            setOpen(false);
            setText("");
        } catch (error) {
            setProblem(errorText(error));
        } finally {
            setBusy(false);
        }
    };

    return (
        <AlertDialog open={open} onOpenChange={change}>
            <AlertDialogTrigger asChild>{trigger}</AlertDialogTrigger>
            <AlertDialogContent className="bg-popover data-[size=default]:sm:max-w-md">
                <AlertDialogHeader>
                    <AlertDialogTitle className="text-base">{title}</AlertDialogTitle>
                    <AlertDialogDescription>{children}</AlertDialogDescription>
                </AlertDialogHeader>
                {reason ? (
                    <div className="space-y-1.5">
                        <Label htmlFor={id}>
                            {reason.label}
                            {reason.required ? null : <span className="font-normal text-muted-foreground">(optional)</span>}
                        </Label>
                        <Textarea
                            id={id} value={text} maxLength={reason.maxLength} rows={3} required={reason.required}
                            aria-invalid={Boolean(problem) && reason.required && !text.trim()}
                            onChange={(event) => setText(event.target.value)}
                        />
                    </div>
                ) : null}
                {problem ? <p role="alert" className="text-danger">{problem}</p> : null}
                <AlertDialogFooter>
                    <AlertDialogCancel disabled={busy}>Back</AlertDialogCancel>
                    <Button variant={destructive ? "destructive" : "default"} disabled={busy} onClick={() => void confirm()}>
                        {busy ? <LoaderCircle className="animate-spin" /> : null}
                        {confirmLabel}
                    </Button>
                </AlertDialogFooter>
            </AlertDialogContent>
        </AlertDialog>
    );
}
