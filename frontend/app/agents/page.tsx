import type { Metadata } from "next";
import { pageMetadata } from "@/lib/site";
import AgentsView from "./view";

export const metadata: Metadata = pageMetadata({path: "/agents", title: "VALORANT agent analytics in pro play", description: "Compare VALORANT agents in professional play: selections, opening duels and damage across VCT 2021–2026, for all maps or one."});

export default function Page() {return <AgentsView/>;}
