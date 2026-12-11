import type { Metadata } from "next";
import { HOME_DESCRIPTION, SITE_NAME, absoluteUrl, pageMetadata } from "@/lib/site";
import OverviewView from "./view";

export const metadata: Metadata = pageMetadata({path: "/", description: HOME_DESCRIPTION});

// Structured data: the name a search engine may show for the whole site beside its results.
const site = {"@context": "https://schema.org", "@type": "WebSite", name: SITE_NAME, url: absoluteUrl("/"), description: HOME_DESCRIPTION, inLanguage: "en"};

export default function Page() {
  return <><script type="application/ld+json" dangerouslySetInnerHTML={{__html: JSON.stringify(site).replace(/</g, "\\u003c")}}/><OverviewView/></>;
}
