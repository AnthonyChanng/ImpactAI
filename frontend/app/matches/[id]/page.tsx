import type { Metadata } from "next";
import { pageMetadata } from "@/lib/site";
import MatchView from "./view";

// The address names the record; its name is fetched in the browser, so the title is general.
export async function generateMetadata({params}: {params: Promise<{id: string}>}): Promise<Metadata> {
  const {id} = await params;
  return pageMetadata({path: `/matches/${encodeURIComponent(id)}`, title: "Match review", description: "One professional VALORANT map, round by round: the win estimate made before each round, the recorded winner, both teams' buys and the full scoreboard."});
}

export default function Page() {return <MatchView/>;}
