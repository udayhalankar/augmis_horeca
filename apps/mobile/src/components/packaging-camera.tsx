import { useRef, useState } from "react";
import { Image, Text, View } from "react-native";
import { CameraView, useCameraPermissions } from "expo-camera";
import type { PackagingEnquiry } from "@nexahoreca/api-client";
import { api } from "../session";
import { crmError } from "../crm-utils";
import { Button, styles } from "./ui";
export function PackagingCamera({ enquiry, onSaved }: { enquiry: PackagingEnquiry; onSaved:(r:PackagingEnquiry)=>void }) {
  const [permission,requestPermission] = useCameraPermissions(); const camera = useRef<CameraView>(null); const [visible,setVisible] = useState(false); const [ready,setReady] = useState(false); const [uri,setUri] = useState(""); const [busy,setBusy] = useState(false); const [error,setError] = useState("");
  async function open(){try{const result = permission?.granted ? permission : await requestPermission();if(!result.granted)throw new Error("Allow camera access to attach a branding photo.");setReady(false);setVisible(true);}catch(e){setError(crmError(e));}}
  async function capture(){setBusy(true);try{const result=await camera.current?.takePictureAsync({quality:.65});if(result){setUri(result.uri);setVisible(false);}}catch(e){setError(crmError(e));}finally{setBusy(false);}}
  async function upload(){setBusy(true);setError("");try{const body=new FormData();body.append("file",{uri,name:"branding.jpg",type:"image/jpeg"} as unknown as Blob);onSaved(await api.portalUpload(enquiry.id,body));setUri("");}catch(e){setError(crmError(e));}finally{setBusy(false);}}
  return <View style={{gap:10}}>{error ? <Text style={styles.error}>{error}</Text>:null}<Button title="Capture branding attachment" secondary disabled={busy || enquiry.files.length>=5} onPress={()=>void open()}/>{visible && <><CameraView ref={camera} facing="back" style={{height:280}} onCameraReady={()=>setReady(true)} onMountError={(e)=>setError(e.message)}/><Button title="Take branding photo" disabled={!ready||busy} onPress={()=>void capture()}/><Button title="Close camera" secondary disabled={busy} onPress={()=>setVisible(false)}/></>}{uri ? <><Image source={{uri}} style={{height:180,resizeMode:"contain"}}/><Button title="Upload branding photo" disabled={busy} onPress={()=>void upload()}/></>:null}<Text style={styles.subtitle}>Photos upload while connected. Use the browser for PDF artwork.</Text></View>;
}
