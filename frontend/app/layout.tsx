import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { HOME_DESCRIPTION, HOME_TITLE, SITE_NAME, SITE_URL } from "@/lib/site";
import "./globals.css";
import "./dashboard.css";

// The defaults every page starts from. Each page.tsx adds its own title, description and
// canonical address with pageMetadata. GOOGLE_SITE_VERIFICATION, read when the dashboard is
// built, is the code Google Search Console gives a site's owner to prove the site is theirs.
export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {default: HOME_TITLE, template: `%s | ${SITE_NAME}`},
  description: HOME_DESCRIPTION,
  applicationName: SITE_NAME,
  ...(process.env.GOOGLE_SITE_VERIFICATION ? {verification: {google: process.env.GOOGLE_SITE_VERIFICATION}} : {}),
};
export default function RootLayout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="en"><body><Shell>{children}</Shell></body></html>;
}
