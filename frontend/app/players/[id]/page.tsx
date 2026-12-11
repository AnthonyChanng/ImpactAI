import type { Metadata } from "next";
import { pageMetadata } from "@/lib/site";
import PlayerView from "./view";

// The address names the record; its name is fetched in the browser, so the title is general.
export async function generateMetadata({params}: {params: Promise<{id: string}>}): Promise<Metadata> {
  const {id} = await params;
  return pageMetadata({path: `/players/${encodeURIComponent(id)}`, title: "Player profile", description: "One professional VALORANT player's VCT record: maps in order of play, K/D, ACS and ADR, and each performance compared with peers on the same agent."});
}

export default function Page() {return <PlayerView/>;}
