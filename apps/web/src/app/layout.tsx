import type { Metadata } from "next";
import "./globals.css";
import { SessionProvider } from "@/components/Session";
import { Shell } from "@/components/Shell";

export const metadata: Metadata = {
  title: "Mylo wardrobe",
  description: "Your wardrobe, catalogued from your own photos.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-GB">
      <body>
        <SessionProvider>
          <Shell>{children}</Shell>
        </SessionProvider>
      </body>
    </html>
  );
}
