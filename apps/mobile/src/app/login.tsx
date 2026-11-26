import { useState } from "react";
import { Redirect, router } from "expo-router";
import { ActivityIndicator, KeyboardAvoidingView, Platform, ScrollView, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Button, styles } from "../components/ui";
import { useSession } from "../session";

export default function Login() {
  const { user, loading, message, signIn } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (loading) return <ActivityIndicator style={styles.screen} />;
  if (user) return <Redirect href="/" />;
  async function submit() {
    setBusy(true); setError("");
    try { await signIn(email, password); setPassword(""); }
    catch (error) { setError(error instanceof Error ? error.message : "Sign in failed."); }
    finally { setBusy(false); }
  }
  return <SafeAreaView style={styles.screen}><KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}><ScrollView contentContainerStyle={[styles.content, { flexGrow: 1, justifyContent: "center" }]} keyboardShouldPersistTaps="handled"><Text style={[styles.title, { color: "#167d88", marginBottom: 25 }]}>NexaHORECA</Text><Text style={styles.eyebrow}>YOUR WORK, CONNECTED</Text><Text style={styles.title}>Welcome back.</Text><Text style={styles.subtitle}>Sign in with your work account.</Text><View style={styles.card}><Text style={styles.label}>Work email</Text><TextInput accessibilityLabel="Work email" autoCapitalize="none" autoComplete="email" keyboardType="email-address" textContentType="username" value={email} onChangeText={setEmail} style={styles.input} /><Text style={styles.label}>Password</Text><TextInput accessibilityLabel="Password" secureTextEntry autoComplete="current-password" textContentType="password" value={password} onChangeText={setPassword} style={styles.input} onSubmitEditing={() => void submit()} />{(error || message) && <Text accessibilityRole="alert" style={styles.error}>{error || message}</Text>}<Button title={busy ? "Signing in…" : "Sign in"} disabled={busy || !email || !password} onPress={() => void submit()} /></View><Button title="Browse public catalogue" secondary onPress={() => router.push("/shop")} /><Button title="Supplier registration / resume" secondary onPress={() => router.push("/supplier-registration")} /><Text style={styles.small}>Need access? Contact your system administrator.</Text></ScrollView></KeyboardAvoidingView></SafeAreaView>;
}

