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
    /** The email of an account that was just created on the register page. */
    const registered = (location.state as { registered?: string } | null)?.registered;
    const [problem, setProblem] = useState<string | null>(null);
    const form = useForm({ resolver: zodResolver(schema), defaultValues: { email: registered ?? "", password: "" } });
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
                {problem ? <Notice tone="danger">{problem}</Notice>
                    : registered ? <Notice tone="success" title="Your account is ready">Sign in with your password to continue.</Notice>
                        : notice ? <Notice tone="info">{notice}</Notice> : null}
                <Field label="Email" error={errors.email?.message}>
                    {(control) => <Input {...control} {...form.register("email")} type="email" autoComplete="username" autoFocus={!registered} />}
                </Field>
                <Field label="Password" error={errors.password?.message}>
                    {(control) => <PasswordInput {...control} {...form.register("password")} autoComplete="current-password" autoFocus={Boolean(registered)} />}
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
