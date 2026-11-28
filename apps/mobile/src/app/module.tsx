import { useEffect, useState } from "react";
import { Redirect, router, useLocalSearchParams } from "expo-router";
import { ScrollView, Text, View } from "react-native";
import type { ModuleInfo } from "@nexahoreca/api-client";
import { api, useSession } from "../session";
import { Button, styles } from "../components/ui";

export default function Module() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user, loading } = useSession();
  const [module, setModule] = useState<ModuleInfo | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (user && id) void api.module(id).then(setModule).catch((error: Error) => setError(error.message)); }, [user, id]);
  if (!loading && !user) return <Redirect href="/login" />;
  if (id === 'commerce') return <Redirect href="/shop" />;
  if (id === 'operations') return <Redirect href="/operations" />;
  if (id === 'reports') return <Redirect href="/reports" />;
  if (id === 'owner') return <Redirect href="/control-tower" />;
  if (id === 'finance') return <Redirect href="/finance" />;
  if (id === 'logistics') return <Redirect href="/logistics" />;
  if (id === 'wms') return <Redirect href="/wms" />;
  if (id === 'srm') return <Redirect href={user?.permissions.includes('srm.portal')?'/supplier':'/procurement'} />;
  if (id === 'service') return <Redirect href="/service" />;
  if (id === 'documents') return <Redirect href="/documents" />;
  if (id === 'work') return <Redirect href="/work" />;
  if (id === 'approvals') return <Redirect href="/approvals" />;
  if (id === 'sales') return <Redirect href="/sales" />;
  if (id === 'crm') return <Redirect href="/crm" />;
  if (id === 'masters') return <Redirect href="/masters" />;
  return <ScrollView style={styles.screen} contentContainerStyle={styles.content}><Text style={styles.eyebrow}>BUSINESS MODULE</Text>{error ? <Text style={styles.error}>{error}</Text> : module ? <><Text style={styles.title}>{module.name}</Text><Text style={styles.subtitle}>{module.description}</Text>{["crm", "sales", "commerce"].includes(id) && user?.permissions.includes("pricing.view") && <Button title="Price enquiry" onPress={() => router.push({ pathname: "/pricing", params: { scope: id } })} />}<View style={styles.card}><Text style={styles.heading}>Your access is configured.</Text><Text style={styles.subtitle}>Business workflows will be added in the corresponding development milestone.</Text></View></> : <Text>Loading…</Text>}</ScrollView>;
}



