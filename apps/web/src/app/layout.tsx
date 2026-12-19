import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "./globals.css";
import "./masters.css";
import "./pricing.css";
import "./crm.css";
import "./sales.css";
import "./commerce.css";
import "./wms.css";
import "./procurement.css";
import "./onboarding.css";
import "./design-system.css";

export const metadata: Metadata = {
  title: "NexaHORECA",
  description: "NexaHORECA application foundation",
};

/* Browsers offer crypto.randomUUID only on https or localhost. Phones and the NexaHORECA apps open the server over plain http
   on the local network, so supply it there from crypto.getRandomValues (available everywhere) before any page code runs. */
const RANDOM_UUID = `(function(){var c=window.crypto;if(!c||typeof c.randomUUID==="function")return;c.randomUUID=function(){var b=c.getRandomValues(new Uint8Array(16));b[6]=b[6]&15|64;b[8]=b[8]&63|128;var h=[];for(var i=0;i<16;i++)h.push((b[i]+256).toString(16).slice(1));return h.slice(0,4).join("")+"-"+h.slice(4,6).join("")+"-"+h.slice(6,8).join("")+"-"+h.slice(8,10).join("")+"-"+h.slice(10).join("");};})();`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className="h-full antialiased"
    >
      <head><script dangerouslySetInnerHTML={{ __html: RANDOM_UUID }} /></head>
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}



