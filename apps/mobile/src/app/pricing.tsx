import { Redirect, useLocalSearchParams } from "expo-router";
import { ActivityIndicator, Text, View } from "react-native";
import { useSession } from "../session";
import { PricingEnquiry } from "../components/pricing-enquiry";
import { styles } from "../components/ui";

export default function Pricing() {
  const { user, loading } = useSession();
  const { scope } = useLocalSearchParams<{ scope?: string }>();
  if (loading) return <ActivityIndicator style={styles.screen} />;
  if (!user) return <Redirect href="/login" />;
  if (!user.permissions.includes("pricing.view")) return <View style={styles.content}><Text style={styles.error}>You do not have access to commercial pricing.</Text></View>;
  const channel = scope === "crm" || scope === "sales" || scope === "commerce" ? scope : undefined;
  return <PricingEnquiry key={`${user.company_id}:${user.id}:${channel}`} scope={channel} />;
}
