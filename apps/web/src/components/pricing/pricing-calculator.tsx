"use client";

import {DataTable} from '@/components/ui/data-table';
import { useEffect, useState } from "react";
import type { BasketInput, BasketResult, Schema } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { defaults, SchemaFields, title } from "@/components/masters/schema-form";
import { ErrorMessage } from "@/components/masters/master-workspace";

const reasonLabels: Record<string, string> = {
  below_minimum_margin: "Price is below the minimum margin",
  salesperson_discount_limit_exceeded: "Requested salesperson discount exceeds the allowed limit",
  discount_approval_threshold_exceeded: "Total discount exceeds the approval threshold",
  minimum_order_not_met: "Order subtotal is below the minimum order",
  simulation_requires_live_repricing: "Simulation — recalculate with the live customer price list and date before proceeding",
};
export const pricingReason = (reason: string) => reasonLabels[reason] || title(reason);
export const money = (amount: string | number, currency: string) => new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(Number(amount));

export function PricingCalculator({ scope }: { scope?: "crm" | "sales" | "commerce" }) {
  const { user } = useSession();
  const [schema, setSchema] = useState<Schema | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [result, setResult] = useState<BasketResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const allowed = Boolean(user?.permissions.includes("pricing.view"));
  useEffect(() => {
    if (!allowed) return;
    let active = true;
    void api.pricingSchema().then((data) => {
      if (!active) return;
      const schema = { ...data, properties: { ...data.properties } };
      if (scope) delete schema.properties!.channel;
      else if (!user?.permissions.includes("commerce.view") && schema.properties?.channel) {
        schema.properties.channel = { ...schema.properties.channel, enum: ["sales", "crm"] };
      }
      setSchema(schema);
      const initial = defaults(schema) as Record<string, unknown>;
      initial.channel = scope === "commerce" ? "ecommerce" : scope || "sales";
      initial.lines = [{ product_id: "", quantity: 1, uom_id: null, salesperson_discount: 0 }];
      setValues(initial);
    }).catch((e: unknown) => { if (active) setError(e); });
    return () => { active = false; };
  }, [allowed, scope, user?.permissions]);
  async function calculate(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(null); setResult(null);
    try { setResult(await api.calculateBasket(values as BasketInput, scope)); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  if (!allowed) return <section className="panel"><h2>Pricing unavailable</h2><p>You do not have permission to use commercial pricing.</p></section>;
  return <div className="pricing-calculator"><form className="panel master-form" onSubmit={(e) => void calculate(e)}>
    <div className="editor-heading"><div><p className="eyebrow">SHARED COMMERCIAL ENGINE</p><h2>Price calculator</h2><p className="muted">Choose a customer, products and quantities. Prices, tax and commercial checks are calculated by the server.</p></div>{scope && <span className="badge success">{scope === "commerce" ? "E-commerce" : scope === "crm" ? "CRM" : "Sales orders"}</span>}</div>
    <ErrorMessage error={error} />
    {schema ? <SchemaFields schema={schema} value={values} onChange={(data) => { setValues(data); setResult(null); }} disabled={busy} /> : <p>Loading pricing options…</p>}
    <div className="form-actions"><button className="button-primary" type="submit" disabled={!schema || busy}>{busy ? "Calculating…" : "Calculate basket"}</button><span className="muted">Order totals exclude delivery charges. Results are estimates and require live repricing when an order is saved.</span></div>
  </form>
  {result && <section className="panel pricing-results" aria-label="Pricing result">
    <div className="editor-heading"><div><p className="eyebrow">CALCULATED ESTIMATE</p><h2>{result.is_simulation ? "Pricing simulation" : "Your price breakdown"}</h2><p className="muted">Valid through {result.quote_valid_until} • {result.currency}</p></div><span className={`badge ${result.can_proceed ? "success" : "warning"}`}>{result.approval_required ? "Approval required" : result.blocking_reasons.length ? "Review required" : "Commercial checks passed"}</span></div>
    {(result.approval_reasons.length > 0 || result.blocking_reasons.length > 0) && <div className="commercial-alert" role="status"><strong>{result.approval_required ? "Approval is required before proceeding." : "Review these commercial conditions."}</strong><ul>{[...result.approval_reasons, ...result.blocking_reasons].map((reason) => <li key={reason}>{pricingReason(reason)}</li>)}</ul></div>}
    <div className="price-summary"><div><span>Subtotal before tax</span><strong>{money(result.net_amount, result.currency)}</strong></div><div><span>Total discount</span><strong>{money(result.discount_amount, result.currency)}</strong></div><div><span>Tax</span><strong>{money(result.tax_amount, result.currency)}</strong></div><div className="price-total"><span>Total before delivery</span><strong>{money(result.total_before_delivery, result.currency)}</strong></div></div>
    <div className="commercial-facts"><p><span>Minimum order</span><strong>{money(result.minimum_order, result.currency)} · {result.minimum_order_met ? "Met" : "Not met"}</strong></p><p><span>Free delivery</span><strong>{result.free_delivery_eligible === null ? "Threshold not configured" : result.free_delivery_eligible ? "Eligible" : `Available from ${money(result.free_delivery_threshold!, result.currency)}`}</strong></p></div>
    {result.lines.map((line, index) => <article className="price-line" key={`${line.product_id}:${index}`}><div className="price-line-heading"><div><h3>{line.product_name}</h3><p className="muted">{line.product_code} • {line.quantity} {line.uom_code} • {line.price_list_name || "Product standard price"}</p></div><strong>{money(line.line_total, result.currency)}</strong></div>
      <div className="price-line-facts"><span>Unit price <strong>{money(line.final_unit_price, result.currency)}</strong></span><span>Discount <strong>{line.discount_percent}%</strong></span><span>GST <strong>{line.tax_rate}%</strong></span><span>Margin <strong>{line.margin_percent === null ? "—" : `${line.margin_percent}%`}</strong></span><span>Floor <strong>{line.minimum_margin}%</strong></span></div>
      {line.approval_reasons.length > 0 && <p className="price-warning">{line.approval_reasons.map(pricingReason).join(" · ")}</p>}
      <details><summary>How this price was calculated</summary><DataTable><thead><tr><th>Rule</th><th>Before / unit</th><th>After / unit</th></tr></thead><tbody>{line.steps.map((step, i) => <tr key={i}><td>{step.label}<small>{title(step.kind)}</small></td><td>{money(step.unit_price_before, result.currency)}</td><td>{money(step.unit_price_after, result.currency)}</td></tr>)}</tbody></DataTable><p className="muted">Base quantity: {line.base_quantity} • Cost: {money(line.cost_amount, result.currency)} • {title(line.tax_treatment)}</p></details>
    </article>)}
  </section>}
  </div>;
}
