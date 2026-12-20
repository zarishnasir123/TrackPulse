import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation } from "react-router";
import { z } from "zod";

import { Field, PasswordInput } from "@/components/shared/field";
import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { Input } from "@/components/ui/input";
import { showServerErrors } from "@/utils/form-errors";

import { signIn, useSession } from "./session";

const schema = z.object({
    email: z.email("Enter a valid email address."),
    password: z.string().min(1, "Enter your password."),
});

export function Component() {
    const notice = useSession((state) => state.notice);
    const location = useLocation();
    const [problem, setProblem] = useState<string | null>(null);
    const form = useForm({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });
    const { errors, isSubmitting } = form.formState;

    const submit = form.handleSubmit(async ({ email, password }) => {
        setProblem(null);
        try {
            await signIn(email, password);
        } catch (error) {
            setProblem(showServerErrors(error, form));
            form.resetField("password");
            form.setFocus("password");
        }
    });

    return (
        <>
            <h1 className="text-2xl font-semibold">Sign in</h1>
            <p className="mt-1 text-muted-foreground">Use the account you have with TrackPulse.</p>
            <form onSubmit={submit} className="mt-7 space-y-4" noValidate>
                {problem ? <Notice tone="danger">{problem}</Notice> : notice ? <Notice tone="info">{notice}</Notice> : null}
                <Field label="Email" error={errors.email?.message}>
                    {(control) => <Input {...control} {...form.register("email")} type="email" autoComplete="username" autoFocus />}
                </Field>
                <Field label="Password" error={errors.password?.message}>
                    {(control) => <PasswordInput {...control} {...form.register("password")} autoComplete="current-password" />}
                </Field>
                <SubmitButton busy={isSubmitting} className="w-full" size="lg">Sign in</SubmitButton>
            </form>
            <p className="mt-6 text-muted-foreground">
                New here?{" "}
                <Link to="/register" state={location.state} className="font-medium text-primary underline-offset-4 hover:underline">
                    Create a customer account
                </Link>
            </p>
        </>
    );
}
