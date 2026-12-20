import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Field, PasswordInput } from "@/components/shared/field";
import { Notice } from "@/components/shared/notice";
import { Panel } from "@/components/shared/page";
import { SubmitButton } from "@/components/shared/submit-button";
import { showServerErrors } from "@/utils/form-errors";

import { changePassword } from "./session";

const schema = z.object({
    current_password: z.string().min(1, "Enter your current password."),
    new_password: z.string().min(8, "Use at least 8 characters."),
    new_password_confirmation: z.string(),
}).refine((values) => values.new_password === values.new_password_confirmation, {
    path: ["new_password_confirmation"], message: "The two passwords are different.",
});

export function PasswordPanel() {
    const [problem, setProblem] = useState<string | null>(null);
    const form = useForm({
        resolver: zodResolver(schema),
        defaultValues: { current_password: "", new_password: "", new_password_confirmation: "" },
    });
    const { errors, isSubmitting } = form.formState;

    const submit = form.handleSubmit(async (passwords) => {
        setProblem(null);
        try {
            await changePassword(passwords);
        } catch (error) {
            setProblem(showServerErrors(error, form));
        }
    });

    return (
        <Panel title="Password" bodyClassName="p-4">
            <form onSubmit={submit} className="space-y-4" noValidate>
                {problem ? <Notice tone="danger">{problem}</Notice> : null}
                <Field label="Current password" error={errors.current_password?.message}>
                    {(control) => <PasswordInput {...control} {...form.register("current_password")} autoComplete="current-password" />}
                </Field>
                <Field label="New password" error={errors.new_password?.message}>
                    {(control) => <PasswordInput {...control} {...form.register("new_password")} autoComplete="new-password" />}
                </Field>
                <Field label="Repeat the new password" error={errors.new_password_confirmation?.message}>
                    {(control) => <PasswordInput {...control} {...form.register("new_password_confirmation")} autoComplete="new-password" />}
                </Field>
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <p className="text-xs text-muted-foreground">You will be signed out on every device.</p>
                    <SubmitButton busy={isSubmitting}>Change password</SubmitButton>
                </div>
            </form>
        </Panel>
    );
}
