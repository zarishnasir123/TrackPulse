import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
    { ignores: ["dist", "coverage", "playwright-report", "test-results"] },
    js.configs.recommended,
    ...tseslint.configs.recommended,
    {
        files: ["src/**/*.{ts,tsx}"],
        languageOptions: { globals: globals.browser },
        plugins: { "react-hooks": reactHooks, "react-refresh": reactRefresh },
        rules: {
            "react-hooks/rules-of-hooks": "error",
            "react-hooks/exhaustive-deps": "error",
            "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
            "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
            "no-restricted-syntax": ["error", {
                selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
                message: "Never render HTML that may contain user input.",
            }],
        },
    },
    // The shadcn components are kept close to their original, including their variant exports.
    { files: ["src/components/ui/**"], rules: { "react-refresh/only-export-components": "off" } },
);
