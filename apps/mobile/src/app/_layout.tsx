import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import * as Notifications from "expo-notifications";
import { SessionProvider } from "../session";

Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
});

export default function Layout() {
  return <SessionProvider><StatusBar style="dark" /><Stack screenOptions={{ headerStyle: { backgroundColor: "#f4f7fa" }, headerTintColor: "#16364e", headerShadowVisible: false }}><Stack.Screen name="operations" options={{title:"Operations & progress"}} /><Stack.Screen name="events" options={{title:"Business events"}} /><Stack.Screen name="index" options={{ title: "NexaHORECA" }} /><Stack.Screen name="login" options={{ headerShown: false }} /><Stack.Screen name="device-tools" options={{ title: "Device tools" }} /><Stack.Screen name="shop" options={{ title: "Business storefront" }} /><Stack.Screen name="procurement" options={{ title: "Procurement" }} /><Stack.Screen name="onboarding" options={{ title: "Supplier onboarding" }} /><Stack.Screen name="supplier-registration" options={{ title: "Supplier registration" }} /><Stack.Screen name="supplier-auctions" options={{title:"My auction invitations"}} /><Stack.Screen name="supplier" options={{ title: "Supplier portal" }} /><Stack.Screen name="logistics" options={{ title: "My deliveries" }} /><Stack.Screen name="wms" options={{ title: "Warehouse" }} /><Stack.Screen name="sales" options={{ title: "Sales desk" }} /><Stack.Screen name="crm" options={{ title: "Sales CRM" }} /><Stack.Screen name="module" options={{ title: "Workspace" }} /></Stack></SessionProvider>;
}



