import type { Game } from "@/types/api";

// What a page prints where the dataset has no value. A gap is never shown as 0.
export const DASH = "—";
const present = (value: number | null | undefined): value is number => value !== null && value !== undefined && Number.isFinite(value);

export const number = (value: number | null | undefined, digits = 0) => present(value) ? value.toLocaleString("en-US", {maximumFractionDigits: digits, minimumFractionDigits: digits}) : DASH;
export const percent = (value: number | null | undefined, digits = 1) => present(value) ? `${number(value * 100, digits)}%` : DASH;
// "numeric__missingindicator_FKPR" is the model's flag for an absent input: read it as "FKPR missing".
export const featureName = (value: string) => value.replace(/^(numeric|category)__/, "").replace(/^missingindicator_(.+)$/, "$1 missing").replaceAll("_", " ");
export const initials = (value: string) => value.slice(0, 2).toUpperCase();

const ordinalRules = new Intl.PluralRules("en-US", {type: "ordinal"});
const ordinalSuffix: Record<string, string> = {one: "st", two: "nd", few: "rd"};

export function ordinal(value: number) {
  const rounded = Math.round(value);
  return `${number(rounded)}${ordinalSuffix[ordinalRules.select(rounded)] ?? "th"}`;
}

const lists = new Intl.ListFormat("en-US", {style: "long", type: "conjunction"});
export const list = (values: string[]) => lists.format(values);

// Seasons as "2021–2024", "2025" or "2021, 2023" when they are not consecutive.
export function seasonRange(seasons: number[]) {
  if (!seasons.length) return DASH;
  const sorted = [...seasons].sort((a, b) => a - b);
  const consecutive = sorted.every((season, i) => i === 0 || season === sorted[i - 1] + 1);
  return sorted.length > 1 && consecutive ? `${sorted[0]}–${sorted.at(-1)}` : sorted.join(", ");
}

// Where a map was played, in the words the dataset has: there is no date.
export const stageLine = (game: Pick<Game, "stage" | "round_name">) => [game.stage, game.round_name].filter(Boolean).join(" · ");
export const mapNumber = (game: Pick<Game, "map_number">) => `Map ${game.map_number}`;

const buyClasses: Record<string, string> = {"eco": "Eco", "semi-eco": "Semi-eco", "semi-buy": "Semi-buy", "full-buy": "Full buy"};
export const buyClass = (value: string) => buyClasses[value] ?? value;

export const candidateName = (value: string) => value.split("__").map(part => part.replaceAll("_", " ")).join(" · ");
