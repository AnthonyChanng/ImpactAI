import type { Metadata } from "next";
import { pageMetadata } from "@/lib/site";
import CoachView from "./view";

export const metadata: Metadata = pageMetadata({path: "/coach", title: "AI Coach: evidence-based performance review", description: "Pick a professional VALORANT performance and get a review plan built from peer benchmarks and the player's earlier maps on the same agent."});

export default function Page() {return <CoachView/>;}
