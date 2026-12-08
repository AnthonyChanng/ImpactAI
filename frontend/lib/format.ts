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

// A candidate is identified as "<kind>__<economy>__<seasons>" (round model) or
// "<recipe>__<seasons>" (player model), for example "xgboost_depth5__economy_routed__2021-2024".
// These are the same parts in words. A part this table does not know keeps its own text.
const candidateParts: Record<string, string> = {
  prior: "Constant prior",
  logistic: "Logistic regression",
  xgboost: "XGBoost",
  xgboost_depth3: "XGBoost, depth 3",
  xgboost_depth5: "XGBoost, depth 5",
  base: "no economy input",
  economy_nan: "one model, economy may be missing",
  economy_routed: "separate fallback without economy",
  kd_only: "K/D only",
  acs_only: "ACS only",
  adr_only: "ADR only",
  acs_context: "ACS with agent, map and length",
  no_openings: "Logistic regression without first kills and first deaths",
  conservative: "Logistic regression on kills, deaths, assists and damage",
  diagnostic_controls_only: "Diagnostic: the other nine players only",
  diagnostic_controls_plus_player: "Diagnostic: the other nine players and the player",
};
const candidatePart = (part: string) => candidateParts[part] ?? (/^\d{4}-\d{4}$/.test(part) ? `trained on ${part.replace("-", "–")}` : part.replaceAll("_", " "));
export const candidateName = (value: string) => value.split("__").map(candidatePart).join(" · ");
// The kind of model alone, where the whole name does not fit.
export const candidateKind = (value: string) => candidatePart(value.split("__")[0]);

// The agents a player has used most, and how many others there are: a long career uses most of
// them, and the list would fill the page.
export function agentSummary(agents: {name: string; count: number}[], shown = 3) {
  const ranked = [...agents].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
  if (ranked.length <= shown + 1) return ranked.map(agent => agent.name).join(" · ");
  return `${ranked.slice(0, shown).map(agent => agent.name).join(" · ")} · ${number(ranked.length - shown)} more agents`;
}
