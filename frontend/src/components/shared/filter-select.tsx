import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const ANY = "any";

/** A filter with a fixed list of choices. The empty string stands for "no filter". */
export function FilterSelect<Value extends string>({ label, anyLabel, value, options, onChange }: {
    label: string;
    anyLabel: string;
    value: Value | "";
    options: { value: Value; label: string }[];
    onChange: (value: Value | "") => void;
}) {
    return (
        <Select value={value || ANY} onValueChange={(chosen) => onChange(chosen === ANY ? "" : (chosen as Value))}>
            <SelectTrigger className="h-9 bg-card" aria-label={label}>
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                <SelectItem value={ANY}>{anyLabel}</SelectItem>
                {options.map((option) => (
                    <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}
