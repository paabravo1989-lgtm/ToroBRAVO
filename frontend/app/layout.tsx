import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import AuthGate from "./auth-gate";

export const metadata: Metadata = {
  title: "TORO BRAVO | Investment Intelligence",
  description: "Multi-market research and paper trading platform",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="es"><body><AuthGate>{children}</AuthGate></body></html>;
}
