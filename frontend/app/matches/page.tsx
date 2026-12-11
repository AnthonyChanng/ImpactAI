import type { Metadata } from "next";
import { pageMetadata } from "@/lib/site";
import MatchesView from "./view";

export const metadata: Metadata = pageMetadata({path: "/matches", title: "VCT match archive, 2021–2026", description: "Browse professional VALORANT maps by season, tournament and map, with full scoreboards and a win estimate made before every round."});

export default function Page() {return <MatchesView/>;}
