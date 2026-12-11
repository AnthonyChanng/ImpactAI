import type { MetadataRoute } from "next";
import { absoluteUrl } from "@/lib/site";

// Nothing is closed to crawlers, /api included: a search engine that renders a page runs its
// scripts, and those fetch the page's data from /api. Closing /api would leave it empty pages.
export default function robots(): MetadataRoute.Robots {
  return {rules: {userAgent: "*", allow: "/"}, sitemap: absoluteUrl("/sitemap.xml")};
}
