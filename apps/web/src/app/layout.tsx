import type { Metadata, Viewport } from "next";
import "@fontsource-variable/albert-sans";
import "./globals.css";
import { SessionProvider } from "@/components/Session";
import { Shell } from "@/components/Shell";
import { ToastProvider } from "@/components/Toast";

export const metadata: Metadata = {
  title: { default: "Mylo", template: "%s · Mylo" },
  description: "Your wardrobe, catalogued from your own photos.",
};

export const viewport: Viewport = {
  themeColor: "#ffffff",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-GB">
      <body>
        <ToastProvider>
          <SessionProvider>
            <Shell>{children}</Shell>
          </SessionProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
