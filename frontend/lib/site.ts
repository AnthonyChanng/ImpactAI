import type { Metadata } from "next";

// What search engines and link previews are told about the site. Only server files read this
// (each route's page.tsx, the layout, robots.ts and sitemap.ts): metadata cannot be exported
// from a file that runs in the browser, which is why a route's interactive code is in view.tsx.

// The address the site is known by. Every page names its own address under it as canonical, so
// a search engine credits this address when the same page is reached another way, such as a
// preview deployment or a query string that only changes a filter. Set SITE_URL where the
// dashboard is built to serve it from another address.
export const SITE_URL = (process.env.SITE_URL || "https://impactai-hazel.vercel.app").replace(/\/+$/, "");
export const SITE_NAME = "ImpactAI";
export const HOME_TITLE = "ImpactAI — VALORANT pro match analytics, VCT 2021–2026";
export const HOME_DESCRIPTION = "Explore 27,000+ pro VALORANT maps from VCT 2021–2026: round-by-round win estimates, players compared with peers on the same agent, and explainable models.";

// The pages the sitemap lists: the ones the navigation links to. Each player and each map has
// a page too. Those are reached from these and are left out, so that a crawler is not invited
// to request tens of thousands of pages from a small API.
export const SECTION_PATHS = ["/", "/players", "/matches", "/agents", "/models", "/coach"];

export const absoluteUrl = (path: string) => new URL(path, `${SITE_URL}/`).toString();

// The metadata of one page. Every field here is the page's own, because Next.js hands a
// field that a page leaves out down from the layout above it, and a canonical address or a
// preview title inherited that way would describe another page. `title` is left out on the
// home page, which takes the layout's default; elsewhere the layout adds the site's name.
export function pageMetadata({path, title, description}: {path: string; title?: string; description: string}): Metadata {
  const shown = title ?? HOME_TITLE;
  return {
    ...(title ? {title} : {}),
    description,
    alternates: {canonical: path},
    openGraph: {type: "website", siteName: SITE_NAME, locale: "en_US", url: path, title: shown, description},
    twitter: {card: "summary", title: shown, description},
  };
}
