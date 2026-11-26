import { useCallback, useRef, useState } from "react";
import { Redirect, useFocusEffect } from "expo-router";
import { Image, Platform, ScrollView, Text, View } from "react-native";
import { CameraView, useCameraPermissions } from "expo-camera";
import * as Location from "expo-location";
import * as Notifications from "expo-notifications";
import { AndroidImportance } from "expo-notifications";
import { hasPermission } from "@nexahoreca/shared";
import { Button, styles } from "../components/ui";
import { useSession } from "../session";

export default function DeviceTools() {
  const { user, loading } = useSession();
  const [permission, requestPermission] = useCameraPermissions();
  const camera = useRef<CameraView>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [focused, setFocused] = useState(false);
  const [scan, setScan] = useState(false);
  const [photo, setPhoto] = useState<string | null>(null);
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  useFocusEffect(useCallback(() => { setFocused(true); return () => { setFocused(false); setCameraOpen(false); }; }, []));
  if (!loading && !user) return <Redirect href="/login" />;
  if (user && !hasPermission(user.permissions, "platform.sync.write")) return <Text style={styles.error}>Your role does not have access to field tools.</Text>;
  async function captureLocation() {
    setError("");
    try {
      const permission = await Location.requestForegroundPermissionsAsync();
      if (!permission.granted) throw new Error("Location permission was declined. You can enable it in device settings.");
      const location = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High });
      setResult(`Location: ${location.coords.latitude.toFixed(6)}, ${location.coords.longitude.toFixed(6)} · accuracy ${Math.round(location.coords.accuracy || 0)} m`);
    } catch (error) { setError(error instanceof Error ? error.message : "Location unavailable."); }
  }
  async function openCamera(scanning: boolean) {
    setError("");
    try {
      const granted = permission?.granted || (await requestPermission()).granted;
      if (!granted) throw new Error("Camera permission was declined. You can enable it in device settings.");
      setScan(scanning); setCameraOpen(true);
    } catch (error) { setError(error instanceof Error ? error.message : "Camera unavailable."); }
  }
  async function takePhoto() {
    try {
      const image = await camera.current?.takePictureAsync({ quality: .6 });
      if (image) { setPhoto(image.uri); setCameraOpen(false); setResult("Photo captured for preview. Document attachment workflows will follow in a later milestone."); }
    } catch { setError("The photo could not be captured."); }
  }
  async function testNotification() {
    setError("");
    try {
      if (Platform.OS === "android") await Notifications.setNotificationChannelAsync("workspace", { name: "Workspace", importance: AndroidImportance.DEFAULT });
      const permission = await Notifications.requestPermissionsAsync();
      if (!permission.granted) throw new Error("Notification permission was declined.");
      await Notifications.scheduleNotificationAsync({ content: { title: "NexaHORECA", body: "Local notifications are ready on this device." }, trigger: null });
      setResult("Local test notification sent. Remote business notifications will be configured in the notifications milestone.");
    } catch (error) { setError(error instanceof Error ? error.message : "Use a native development build to test notifications."); }
  }
  return <ScrollView style={styles.screen} contentContainerStyle={styles.content}><Text style={styles.eyebrow}>DEVICE READINESS</Text><Text style={styles.title}>Tools for field work</Text><Text style={styles.subtitle}>Permissions are requested when you choose a tool. Location is captured only while you use this screen.</Text><View style={styles.card}><Text style={styles.heading}>Location</Text><Button title="Capture current location" onPress={() => void captureLocation()} /></View><View style={styles.card}><Text style={styles.heading}>Camera & barcode</Text><Button title="Take a photo" onPress={() => void openCamera(false)} /><Button title="Scan a barcode" secondary onPress={() => void openCamera(true)} />{focused && cameraOpen && <><CameraView ref={camera} style={{ height: 280, borderRadius: 12 }} facing="back" barcodeScannerSettings={{ barcodeTypes: ["qr", "ean13", "code128"] }} onBarcodeScanned={scan ? ({ data, type }) => { setResult(`${type}: ${data}`); setCameraOpen(false); } : undefined} />{!scan && <Button title="Capture photo" onPress={() => void takePhoto()} />}<Button title="Close camera" secondary onPress={() => setCameraOpen(false)} /></>}{photo && <Image source={{ uri: photo }} style={{ height: 180, borderRadius: 10 }} />}</View><View style={styles.card}><Text style={styles.heading}>Notifications</Text><Text style={styles.small}>Allow notifications and send a local test.</Text><Button title="Test notifications" onPress={() => void testNotification()} /></View>{result && <Text style={styles.subtitle}>{result}</Text>}{error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}</ScrollView>;
}
