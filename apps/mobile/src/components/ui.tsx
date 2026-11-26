import { Pressable, StyleSheet, Text, type StyleProp, type ViewStyle } from "react-native";

export function Button({ title, onPress, disabled, secondary, style }: { title: string; onPress: () => void; disabled?: boolean; secondary?: boolean; style?: StyleProp<ViewStyle> }) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress}
    style={[styles.button, secondary && styles.secondaryButton, disabled && { opacity: .5 }, style]}><Text style={[styles.buttonText, secondary && { color: "#167d88" }]}>{title}</Text></Pressable>;
}
export const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: "#f4f7fa" }, content: { padding: 22, gap: 18, paddingBottom: 45 },
  title: { fontSize: 29, fontWeight: "700", color: "#16364e" }, subtitle: { fontSize: 14, lineHeight: 22, color: "#75879b" },
  eyebrow: { color: "#167d88", fontWeight: "700", fontSize: 10, letterSpacing: 2 },
  card: { backgroundColor: "white", borderRadius: 14, padding: 20, gap: 12, borderWidth: 1, borderColor: "#e2eaf0" },
  heading: { fontSize: 18, fontWeight: "700", color: "#16364e" }, label: { fontSize: 13, fontWeight: "600", color: "#435e72" },
  input: { backgroundColor: "white", borderWidth: 1, borderColor: "#cfdbe3", borderRadius: 9, padding: 13, fontSize: 16, color: "#16364e" },
  button: { backgroundColor: "#167d88", padding: 14, minHeight: 48, borderRadius: 9, alignItems: "center", justifyContent: "center" },
  secondaryButton: { backgroundColor: "#e8f3f4" }, buttonText: { color: "white", fontWeight: "600", fontSize: 14 },
  error: { color: "#a33c31", backgroundColor: "#fff0ed", padding: 13, borderRadius: 8 },
  row: { flexDirection: "row", gap: 12, alignItems: "center", flexWrap: "wrap" }, small: { fontSize: 11, color: "#75879b" },
});
