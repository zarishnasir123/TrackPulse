import { create } from "zustand";

export type ThemeChoice = "light" | "dark" | "system";

const THEME_KEY = "trackpulse-theme";
const SIDEBAR_KEY = "trackpulse-sidebar";
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

function savedTheme(): ThemeChoice {
    const saved = localStorage.getItem(THEME_KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
}

const isDark = (theme: ThemeChoice) => theme === "dark" || (theme === "system" && systemDark.matches);

interface UiState {
    theme: ThemeChoice;
    /** What the choice means right now. Maps and charts need to know, because CSS does not reach them. */
    dark: boolean;
    sidebarCollapsed: boolean;
}

export const useUi = create<UiState>(() => ({
    theme: savedTheme(),
    dark: isDark(savedTheme()),
    sidebarCollapsed: localStorage.getItem(SIDEBAR_KEY) === "collapsed",
}));

function apply(theme: ThemeChoice) {
    const dark = isDark(theme);
    document.documentElement.classList.toggle("dark", dark);
    useUi.setState({ theme, dark });
}

export function setTheme(theme: ThemeChoice) {
    localStorage.setItem(THEME_KEY, theme);
    apply(theme);
}

export function toggleSidebar() {
    const sidebarCollapsed = !useUi.getState().sidebarCollapsed;
    localStorage.setItem(SIDEBAR_KEY, sidebarCollapsed ? "collapsed" : "open");
    useUi.setState({ sidebarCollapsed });
}

systemDark.addEventListener("change", () => {
    if (useUi.getState().theme === "system") {
        apply("system");
    }
});
