import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import "./globals.css";
import "./dashboard.css";

export const metadata: Metadata = {title: "ImpactAI — Performance Intelligence", description: "Explainable performance analysis of professional VALORANT matches from the VCT seasons 2021 to 2026."};
export default function RootLayout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="en"><body><Shell>{children}</Shell></body></html>;
}
