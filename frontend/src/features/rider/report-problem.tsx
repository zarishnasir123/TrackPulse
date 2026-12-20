import { zodResolver } from "@hookform/resolvers/zod";
import { TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Field } from "@/components/shared/field";
import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { EXCEPTION_REASONS } from "@/features/delivery/status";
import type { ExceptionReason, RiderDelivery } from "@/types/api";
import { showServerErrors } from "@/utils/form-errors";

import { reportStep } from "./api";

const reasons = Object.keys(EXCEPTION_REASONS) as ExceptionReason[];

const schema = z.object({
    reason_code: z.enum(reasons as [ExceptionReason, ...ExceptionReason[]], "Choose what happened."),
    description: z.string().trim().max(500, "Use at most 500 characters."),
});

/** Stops the delivery until a dispatcher has decided. */
export function ReportProblem({ delivery }: { delivery: RiderDelivery }) {
    const [open, setOpen] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const form = useForm<z.input<typeof schema>, unknown, z.output<typeof schema>>({
        resolver: zodResolver(schema), defaultValues: { description: "" },
    });
    const { errors, isSubmitting } = form.formState;
    const change = (next: boolean) => {
        setOpen(next);
        setProblem(null);
        form.reset();
    };
    const submit = form.handleSubmit(async (report) => {
        setProblem(null);
        try {
            await reportStep(delivery.id, "report-exception", report);
            change(false);
            toast.success("The dispatcher knows about it");
        } catch (error) {
            setProblem(showServerErrors(error, form));
        }
    });

    return (
        <Dialog open={open} onOpenChange={change}>
            <DialogTrigger asChild>
                <Button variant="ghost" className="w-full text-muted-foreground"><TriangleAlert /> Report a problem</Button>
            </DialogTrigger>
            <DialogContent className="bg-popover sm:max-w-md">
                <form onSubmit={submit} noValidate className="space-y-4">
                    <DialogHeader>
                        <DialogTitle className="text-base">Report a problem</DialogTitle>
                        <DialogDescription>The delivery stops until a dispatcher has decided how it goes on.</DialogDescription>
                    </DialogHeader>
                    {problem ? <Notice tone="danger">{problem}</Notice> : null}
                    <Field label="What happened?" error={errors.reason_code?.message}>
                        {(control) => (
                            <Controller
                                control={form.control} name="reason_code"
                                render={({ field }) => (
                                    <Select value={field.value ?? ""} onValueChange={field.onChange}>
                                        <SelectTrigger {...control} ref={field.ref} className="w-full"><SelectValue placeholder="Choose a reason" /></SelectTrigger>
                                        <SelectContent>
                                            {reasons.map((reason) => <SelectItem key={reason} value={reason}>{EXCEPTION_REASONS[reason]}</SelectItem>)}
                                        </SelectContent>
                                    </Select>
                                )}
                            />
                        )}
                    </Field>
                    <Field label="Details" optional error={errors.description?.message}>
                        {(control) => <Textarea {...control} {...form.register("description")} rows={3} maxLength={500} />}
                    </Field>
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => change(false)}>Back</Button>
                        <SubmitButton busy={isSubmitting} variant="destructive">Send the report</SubmitButton>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}
