const BROWSERS = [["Edg/", "Edge"], ["OPR/", "Opera"], ["Firefox/", "Firefox"], ["Chrome/", "Chrome"], ["Safari/", "Safari"]] as const;
const SYSTEMS = [["Android", "Android"], ["iPhone", "iPhone"], ["iPad", "iPad"], ["Windows", "Windows"], ["Mac OS", "macOS"], ["Linux", "Linux"]] as const;

/** "Chrome on Windows" instead of a user agent. It is only there to help people recognise a device. */
export function deviceName(userAgent: string) {
    const browser = BROWSERS.find(([mark]) => userAgent.includes(mark))?.[1];
    const system = SYSTEMS.find(([mark]) => userAgent.includes(mark))?.[1];
    return browser && system ? `${browser} on ${system}` : userAgent.slice(0, 60) || "Unknown device";
}

export function isPhone(userAgent: string) {
    return /Android|iPhone/.test(userAgent);
}
