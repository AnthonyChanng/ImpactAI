import type { Metadata } from "next";
import { pageMetadata } from "@/lib/site";
import PlayersView from "./view";

export const metadata: Metadata = pageMetadata({path: "/players", title: "VCT player stats and performance index", description: "Search 15,000+ professional VALORANT players from VCT 2021–2026 and compare K/D, ACS, ADR and a contextual performance index by agent, map and season."});

export default function Page() {return <PlayersView/>;}
