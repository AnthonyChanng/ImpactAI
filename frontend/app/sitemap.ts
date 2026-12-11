import type { MetadataRoute } from "next";
import { SECTION_PATHS, absoluteUrl } from "@/lib/site";

export default function sitemap(): MetadataRoute.Sitemap {
  return SECTION_PATHS.map(path => ({url: absoluteUrl(path)}));
}
