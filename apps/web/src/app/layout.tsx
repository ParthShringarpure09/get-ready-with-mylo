import type { Metadata } from "next";
import "@fontsource-variable/geist";
import "./globals.css";
import { SessionProvider } from "@/components/Session";
import { Shell } from "@/components/Shell";
import { ToastProvider } from "@/components/Toast";

export const metadata: Metadata = {
  title: "Mylo",
  description: "Your wardrobe, catalogued from your own photos.",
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
