import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router";
import { z } from "zod";

import { Field, PasswordInput } from "@/components/shared/field";
import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { Input } from "@/components/ui/input";
import { showServerErrors } from "@/utils/form-errors";

import { register } from "./session";

// The same rules as Django's, so that most mistakes show before anything is sent. Django decides.
const schema = z.object({
    username: z.string().trim().min(1, "Choose a username.").max(150, "Use at most 150 characters.")
        .regex(/^[\p{L}\p{N}_.@+-]+$/u, "Use only letters, numbers and @ . + - _"),
    email: z.email("Enter a valid email address.").max(254),
    password1: z.string().min(8, "Use at least 8 characters."),
    password2: z.string(),
}).refine((values) => values.password1 === values.password2, {
    path: ["password2"], message: "The two passwords are different.",
});

export function Component() {
    const location = useLocation();
    const navigate = useNavigate();
    const [problem, setProblem] = useState<string | null>(null);
    const form = useForm({
        resolver: zodResolver(schema), defaultValues: { username: "", email: "", password1: "", password2: "" },
    });
    const { errors, isSubmitting } = form.formState;

    const submit = form.handleSubmit(async (account) => {
        setProblem(null);
        try {
            const user = await register(account);
            // The page that was asked for before stays the goal after signing in.
            void navigate("/login", { replace: true, state: { ...(location.state as object | null), registered: user.email } });
        } catch (error) {
            setProblem(showServerErrors(error, form));
        }
    });

    return (
        <>
            <h1 className="text-2xl font-semibold">Create your account</h1>
            <p className="mt-1 text-muted-foreground">
                For customers who send parcels. Riders and dispatchers get their account from an administrator.
            </p>
            <form onSubmit={submit} className="mt-7 space-y-4" noValidate>
                {problem ? <Notice tone="danger">{problem}</Notice> : null}
                <Field label="Username" error={errors.username?.message}>
                    {(control) => <Input {...control} {...form.register("username")} autoComplete="nickname" autoFocus />}
                </Field>
                <Field label="Email" error={errors.email?.message}>
                    {(control) => <Input {...control} {...form.register("email")} type="email" autoComplete="username" />}
                </Field>
                <Field label="Password" error={errors.password1?.message} hint="At least 8 characters, and not only numbers.">
                    {(control) => <PasswordInput {...control} {...form.register("password1")} autoComplete="new-password" />}
                </Field>
                <Field label="Repeat the password" error={errors.password2?.message}>
                    {(control) => <PasswordInput {...control} {...form.register("password2")} autoComplete="new-password" />}
                </Field>
                <SubmitButton busy={isSubmitting} className="w-full" size="lg">Create account</SubmitButton>
            </form>
            <p className="mt-6 text-muted-foreground">
                Already registered?{" "}
                <Link to="/login" state={location.state} className="font-medium text-primary underline-offset-4 hover:underline">Sign in</Link>
            </p>
        </>
    );
}
