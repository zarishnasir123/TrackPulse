import type { FieldValues, Path, UseFormReturn } from "react-hook-form";

import { toApiError } from "@/services/api-client";

/** Show the server's messages at their fields. Return the message that belongs to no field. */
export function showServerErrors<Values extends FieldValues>(error: unknown, form: UseFormReturn<Values>): string | null {
    const { fields, message } = toApiError(error);
    const values = form.getValues();
    const known = Object.entries(fields).filter(([name]) => name in values);
    known.forEach(([name, messages], index) => {
        form.setError(name as Path<Values>, { type: "server", message: messages[0] }, { shouldFocus: index === 0 });
    });
    return known.length > 0 ? null : (Object.values(fields).flat()[0] ?? message);
}
