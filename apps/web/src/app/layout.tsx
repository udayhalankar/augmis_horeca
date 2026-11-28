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

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className="h-full antialiased"
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}



