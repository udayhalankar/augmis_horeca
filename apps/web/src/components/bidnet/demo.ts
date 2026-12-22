/* BIDNET front-end preview: sample data only. Nothing here is read from or saved to the server.
   Company and person names are made up for the preview. */

export const inr = (value: number) => new Intl.NumberFormat("en-IN", {style: "currency", currency: "INR", maximumFractionDigits: 0}).format(value);
export const pct = (value: number) => `${value.toFixed(1)}%`;

export type DemoAuction = {code: string; title: string; category: string; status: "live" | "draft" | "pending_approval" | "evaluation" | "awarded" | "scheduled";
  closes: string; best?: number; start: number; bids?: number; suppliers: number; owner: string; edited?: string};

export const AUCTIONS: DemoAuction[] = [
  {code: "RA-2026-0010", title: "Banquet chafing dishes & buffet ware", category: "Tableware & buffet", status: "live", closes: "Ends in 00:44:12", start: 412000, best: 361500, bids: 23, suppliers: 5, owner: "Priya Nair"},
  {code: "RA-2026-0011", title: "Housekeeping chemicals · annual contract", category: "Cleaning & hygiene", status: "pending_approval", closes: "Opens 29 Dec, 11:00", start: 1860000, suppliers: 6, owner: "Rahul Mehta"},
  {code: "RA-2026-0012", title: "Disposable food containers · Q1", category: "Disposables & packaging", status: "scheduled", closes: "Opens 30 Dec, 15:00", start: 640000, suppliers: 7, owner: "Priya Nair"},
  {code: "RA-2026-0008", title: "Room amenities kits · 120 rooms", category: "Amenities & linen", status: "evaluation", closes: "Closed 20 Dec", start: 935000, best: 802800, bids: 31, suppliers: 4, owner: "Anil Kumar"},
  {code: "RA-2026-0006", title: "Commercial dishwasher · 2 units", category: "Kitchen equipment", status: "awarded", closes: "Closed 12 Dec", start: 1240000, best: 1068000, bids: 17, suppliers: 3, owner: "Rahul Mehta"},
];

export const DRAFTS: DemoAuction[] = [
  {code: "Draft", title: "Bed linen & towels · 3 properties", category: "Amenities & linen", status: "draft", closes: "—", start: 2150000, suppliers: 0, owner: "Priya Nair", edited: "Last edited today"},
  {code: "Draft", title: "Kitchen exhaust AMC · 12 months", category: "Kitchen equipment", status: "draft", closes: "—", start: 480000, suppliers: 0, owner: "Anil Kumar", edited: "Last edited yesterday"},
];

export const ALERTS = [
  {tone: "warning" as const, text: "2 supplier clarifications on RA-2026-0010 await a reply", href: "/bidnet/disputes"},
  {tone: "danger" as const, text: "Dispute D-003 on PO-2026-0042 is past its reply deadline", href: "/bidnet/disputes"},
  {tone: "info" as const, text: "Finance approval needed for contract CT-2026-0007", href: "/bidnet/contracts/approval"},
  {tone: "warning" as const, text: "RA-2026-0010 closes in under an hour", href: "/auctions"},
];

/** Final bids of RA-2026-0008 (room amenities kits), for evaluation and comparison. */
export type DemoBid = {id: string; supplier: string; city: string; total: number; technical: number; commercial: number; delivery: number; leadDays: number;
  payment: string; freight: string; freightCharge?: number; warranty: string; certifications: string[]; deviations: string; risk: string; lines: {item: string; qty: number; uom: string; unit: number}[]};

const RAW_BIDS: Omit<DemoBid, "total">[] = [
  {id: "s1", supplier: "Sunrise Hospitality Supplies", city: "Mumbai", technical: 92, commercial: 95, delivery: 90, leadDays: 12, payment: "45 days", freight: "Included", warranty: "Replacement of damaged kits within 7 days",
    certifications: ["ISO 9001", "BIS (toiletries)", "FSC paper"], deviations: "None", risk: "Low · supplied 3 of our hotels in 2026",
    lines: [{item: "Amenity kit · standard room", qty: 9000, uom: "kit", unit: 58}, {item: "Amenity kit · suite", qty: 1200, uom: "kit", unit: 142}, {item: "Dental & shaving kit", qty: 6000, uom: "kit", unit: 18.4}]},
  {id: "s2", supplier: "Coastal Guest Care", city: "Goa", technical: 88, commercial: 90, delivery: 96, leadDays: 8, payment: "30 days", freight: "Included", warranty: "Replacement within 10 days",
    certifications: ["ISO 9001", "BIS (toiletries)"], deviations: "Suite kit bottle size 30 ml instead of 35 ml", risk: "Low",
    lines: [{item: "Amenity kit · standard room", qty: 9000, uom: "kit", unit: 59.5}, {item: "Amenity kit · suite", qty: 1200, uom: "kit", unit: 138}, {item: "Dental & shaving kit", qty: 6000, uom: "kit", unit: 18.9}]},
  {id: "s3", supplier: "Metro Hotel Essentials", city: "Delhi", technical: 85, commercial: 88, delivery: 82, leadDays: 18, payment: "60 days", freight: "Extra · ₹14,000", freightCharge: 14000, warranty: "Replacement within 15 days",
    certifications: ["ISO 9001"], deviations: "Eco packaging not available for dental kit", risk: "Medium · new supplier, one reference",
    lines: [{item: "Amenity kit · standard room", qty: 9000, uom: "kit", unit: 61}, {item: "Amenity kit · suite", qty: 1200, uom: "kit", unit: 146}, {item: "Dental & shaving kit", qty: 6000, uom: "kit", unit: 19.4}]},
  {id: "s4", supplier: "Green Leaf Amenities", city: "Bengaluru", technical: 94, commercial: 84, delivery: 88, leadDays: 14, payment: "30 days", freight: "Included", warranty: "Replacement within 7 days",
    certifications: ["ISO 9001", "ISO 14001", "BIS (toiletries)", "Cruelty free"], deviations: "None", risk: "Low",
    lines: [{item: "Amenity kit · standard room", qty: 9000, uom: "kit", unit: 63}, {item: "Amenity kit · suite", qty: 1200, uom: "kit", unit: 151}, {item: "Dental & shaving kit", qty: 6000, uom: "kit", unit: 19.6}]},
];

export const lineTotal = (lines: DemoBid["lines"]) => lines.reduce((sum, l) => sum + l.qty * l.unit, 0);
/** Delivered total: line prices plus any freight charged extra. */
export const BIDS: DemoBid[] = RAW_BIDS.map(b => ({...b, total: lineTotal(b.lines) + (b.freightCharge ?? 0)})).sort((a, b) => a.total - b.total);
export const START_PRICE_0008 = 935000;

export const TEAM = [
  {name: "Priya Nair", role: "Procurement lead", duty: "Auction owner", limit: 500000, active: true},
  {name: "Anil Kumar", role: "Category manager", duty: "Evaluator", limit: 0, active: true},
  {name: "Sneha Iyer", role: "Legal reviewer", duty: "Contract review", limit: 0, active: true},
  {name: "Vikram Shah", role: "Finance approver", duty: "Financial approval", limit: 2500000, active: true},
  {name: "Rahul Mehta", role: "Procurement buyer", duty: "Auction owner", limit: 250000, active: false},
];

export const PERMISSIONS = ["Create / edit auctions", "Invite suppliers", "View live bids", "Evaluate suppliers", "Recommend award", "Draft PO / contract", "Approve contracts", "Answer clarifications"];
export const ROLE_MATRIX: Record<string, boolean[]> = {
  "Procurement lead": [true, true, true, true, true, true, false, true],
  "Procurement buyer": [true, true, true, false, false, true, false, true],
  "Category manager": [false, false, true, true, true, false, false, true],
  "Legal reviewer": [false, false, false, false, false, false, true, true],
  "Finance approver": [false, false, true, false, false, false, true, false],
};
