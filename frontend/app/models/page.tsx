import type { Metadata } from "next";
import { pageMetadata } from "@/lib/site";
import ModelsView from "./view";

export const metadata: Metadata = pageMetadata({path: "/models", title: "Inside the models: evaluation and limits", description: "How ImpactAI's round and player models were trained, compared with simple baselines and scored once on a held-out season, with their stated limits."});

export default function Page() {return <ModelsView/>;}
