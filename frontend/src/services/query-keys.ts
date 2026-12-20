/** Keys of everything the app caches. A shorter key stands for all that start with it. */
export const keys = {
    orders: ["orders"] as const,
    orderList: (filters: object) => ["orders", "list", filters] as const,
    orderSummary: ["orders", "summary"] as const,
    order: (id: number) => ["orders", "detail", id] as const,

    rider: ["rider"] as const,
    riderProfile: ["rider", "profile"] as const,
    riderPerformance: (period: object) => ["rider", "performance", period] as const,
    activeOffer: ["rider", "offers", "active"] as const,
    offers: (page: number) => ["rider", "offers", "list", page] as const,
    activeDelivery: ["rider", "deliveries", "active"] as const,
    riderDeliveries: (page: number) => ["rider", "deliveries", "list", page] as const,

    dispatch: ["dispatch"] as const,
    dispatchOrders: ["dispatch", "orders"] as const,
    dispatchOrderList: (filters: object) => ["dispatch", "orders", "list", filters] as const,
    dispatchOrder: (id: number) => ["dispatch", "orders", "detail", id] as const,
    jobs: ["dispatch", "jobs"] as const,
    jobList: (filters: object) => ["dispatch", "jobs", "list", filters] as const,
    job: (id: number) => ["dispatch", "jobs", "detail", id] as const,
    jobAttempts: (id: number) => ["dispatch", "jobs", "attempts", id] as const,
    candidates: (deliveryId: number) => ["dispatch", "candidates", deliveryId] as const,
    riders: ["dispatch", "riders"] as const,
    riderList: (filters: object) => ["dispatch", "riders", "list", filters] as const,
    exceptions: ["dispatch", "exceptions"] as const,
    exceptionList: (filters: object) => ["dispatch", "exceptions", "list", filters] as const,
    activity: ["dispatch", "activity"] as const,

    analytics: ["analytics"] as const,
    overview: ["analytics", "overview"] as const,
    daily: (period: object) => ["analytics", "daily", period] as const,
    riderFigures: (period: object) => ["analytics", "riders", period] as const,
    orderActivity: (period: object) => ["analytics", "activity", period] as const,

    notificationList: (filters: object) => ["notifications", "list", filters] as const,
    unread: ["notifications", "unread"] as const,

    sessions: ["sessions"] as const,
    route: (from: string, to: string) => ["route", from, to] as const,
};
