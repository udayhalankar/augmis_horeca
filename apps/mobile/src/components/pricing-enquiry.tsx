import { useState } from "react";
import { ActivityIndicator, ScrollView, Text, TextInput, View } from "react-native";
import type { BasketResult, Lookup } from "@nexahoreca/api-client";
import {NativeReferenceInput} from "./reference-input";
import { api } from "../session";
import { Button, styles } from "./ui";

function LookupField({ label, resource, selected, onSelect }: {
  label: string; resource: string; selected: Lookup | null; onSelect: (value: Lookup | null) => void;
}) {
  return <NativeReferenceInput label={label} resource={resource} value={selected?.id} onChange={value=>onSelect(value?{id:String(value),code:'',name:''}:null)}/>;
}

const reason = (value: string) => value.replaceAll("_", " ").replace(/^./, (s) => s.toUpperCase());

export function PricingEnquiry({ scope }: { scope?: "crm" | "sales" | "commerce" }) {
  const [customer, setCustomer] = useState<Lookup | null>(null);
  const [product, setProduct] = useState<Lookup | null>(null);
  const [uom, setUom] = useState<Lookup | null>(null);
  const [quantity, setQuantity] = useState("1");
  const [discount, setDiscount] = useState("0");
  const [result, setResult] = useState<BasketResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function calculate() {
    if (!customer || !product) return;
    setBusy(true); setError(""); setResult(null);
    try { setResult(await api.calculateBasket({ customer_id: customer.id, channel: scope === "commerce" ? "ecommerce" : scope || "sales",
      lines: [{ product_id: product.id, quantity, uom_id: uom?.id || null, salesperson_discount: discount }] }, scope)); }
    catch (e) { setError(e instanceof Error ? e.message : "Cannot calculate pricing."); }
    finally { setBusy(false); }
  }
  const amount = (value: string) => `${result?.currency || ""} ${Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return <ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled"><Text style={styles.eyebrow}>SHARED COMMERCIAL ENGINE</Text><Text style={styles.title}>Price enquiry</Text><Text style={styles.subtitle}>Live customer pricing, tax and approval checks. A connection is required. This preview contains one product; the browser calculator supports a full basket.</Text>
    <View style={styles.card} pointerEvents={busy ? "none" : "auto"}><LookupField label="Customer" resource="customers" selected={customer} onSelect={(v) => { setCustomer(v); setResult(null); }} /><LookupField label="Product" resource="products" selected={product} onSelect={(v) => { setProduct(v); setUom(null); setResult(null); }} /><LookupField label="Order UOM" resource="uoms" selected={uom} onSelect={(v) => { setUom(v); setResult(null); }} /><Text style={styles.small}>Leave Order UOM blank to use the product’s sales UOM.</Text><Text style={styles.label}>Quantity</Text><TextInput accessibilityLabel="Quantity" editable={!busy} style={styles.input} value={quantity} onChangeText={(v) => { setQuantity(v); setResult(null); }} keyboardType="decimal-pad" /><Text style={styles.label}>Salesperson discount %</Text><TextInput accessibilityLabel="Salesperson discount percent" editable={!busy} style={styles.input} value={discount} onChangeText={(v) => { setDiscount(v); setResult(null); }} keyboardType="decimal-pad" /><Button title={busy ? "Calculating…" : "Calculate price"} disabled={busy || !customer || !product} onPress={() => void calculate()} />{busy && <ActivityIndicator />}{error !== "" && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}</View>
    {result && <View style={styles.card}><Text style={styles.heading}>{result.approval_required ? "Approval required" : result.can_proceed ? "Commercial checks passed" : "Review required"}</Text><Text style={styles.title}>{amount(result.total_before_delivery)}</Text><Text style={styles.small}>Total before delivery</Text><Text style={styles.subtitle}>Subtotal: {amount(result.net_amount)}{"\n"}Discount: {amount(result.discount_amount)}{"\n"}Tax: {amount(result.tax_amount)}{"\n"}Minimum order: {amount(result.minimum_order)} · {result.minimum_order_met ? "Met" : "Not met"}{"\n"}Free delivery: {result.free_delivery_eligible == null ? "Not configured" : result.free_delivery_eligible ? "Eligible" : "Not eligible"}</Text>{[...result.approval_reasons, ...result.blocking_reasons].map((r) => <Text key={r} style={styles.error}>{reason(r)}</Text>)}{result.lines.map((line, i) => <View key={i} style={{ gap: 8 }}><Text style={styles.heading}>{line.product_name}</Text><Text style={styles.subtitle}>{line.quantity} {line.uom_code} · {line.price_list_name}{"\n"}Unit price: {amount(line.final_unit_price)}{"\n"}Margin: {line.margin_percent ?? "—"}% · floor {line.minimum_margin}%</Text>{line.steps.map((step, index) => <Text key={index} style={styles.small}>{step.label}: {amount(step.unit_price_after)} / {line.uom_code}</Text>)}</View>)}<Text style={styles.small}>Valid through {result.quote_valid_until}. An estimate does not grant approval; reprice when saving an order.</Text></View>}
  </ScrollView>;
}
