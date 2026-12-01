/* Storefront information pages, shared by the server routes and the client pages. */
export type InfoPage = "about" | "careers" | "customer-care" | "track-order" | "support";
export const INFO_PAGES: Record<InfoPage, string> = {about: "About us", careers: "Careers", "customer-care": "Customer care", "track-order": "Track your order", support: "Complaints & returns"};
