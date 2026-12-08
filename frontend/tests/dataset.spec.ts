import { expect, test } from "@playwright/test";

// What the VCT dataset changed: seasons and tournaments in place of dates, gaps shown as gaps,
// economy on rounds, and the data credit. Fixture players 8427 and 8428 and game 60896 carry
// the gaps (see fixture-server.mjs).
const pages = ["/", "/players", "/players/8419", "/matches", "/matches/60896", "/agents", "/models", "/coach?player=8419"];
const kaggle = "https://www.kaggle.com/datasets/ryanluong1/valorant-champion-tour-2021-2023-data";

test("every page credits the dataset and none mentions a patch", async ({page}) => {
  for (const path of pages) {
    await page.goto(path);
    const footer = page.getByRole("contentinfo");
    await expect(footer.getByRole("link", {name: "Valorant Champion Tour 2021-2026 Data"})).toHaveAttribute("href", kaggle);
    await expect(footer).toContainText("collected from VLR.gg");
    await expect(footer).toContainText("non-commercial fan project, not affiliated with or endorsed by Riot Games or VLR.gg");
    await expect(page.getByRole("status").filter({hasText: "Loading"})).toHaveCount(0);
    await expect(page.locator("main")).not.toContainText(/patch/i);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1), `${path} overflows`).toBe(false);
  }
});

test("match filters live in the URL and the tournament list follows the season", async ({page}) => {
  const requests: string[] = [];
  page.on("request", request => {
    const url = new URL(request.url());
    if (url.pathname === "/api/matches") requests.push(url.search);
  });
  await page.goto("/matches");
  const season = page.getByRole("combobox", {name: "Filter by season"});
  const tournament = page.getByRole("combobox", {name: "Filter by tournament"});
  const results = page.getByRole("list", {name: "Matches"}).getByRole("link");
  await expect(results).toHaveCount(3);
  await expect(tournament.locator("option")).toHaveText(["All tournaments", "Fixture Kickoff", "Fixture Masters"]);
  await expect(tournament.locator("optgroup")).toHaveCount(2);
  await season.selectOption("2025");
  await expect(page).toHaveURL(/season=2025/);
  await expect(results).toHaveCount(2);
  await expect(tournament.locator("option")).toHaveText(["All 2025 tournaments", "Fixture Masters"]);
  await tournament.selectOption({label: "Fixture Masters"});
  await expect(page).toHaveURL(/season=2025&tournament_id=501/);
  await expect(results).toHaveCount(2);
  await expect(results.first().locator(".match-where")).toHaveText("Fixture Masters2025 · Group Stage · Week 1");
  // Changing season drops a tournament that belongs to the other one.
  await season.selectOption("2026");
  await expect(page).not.toHaveURL(/tournament_id/);
  await expect(results).toHaveCount(1);
  await page.reload();
  await expect(season).toHaveValue("2026");
  await page.goto("/matches?tournament_id=501");
  await expect(tournament).toHaveValue("501");
  await expect(results).toHaveCount(2);
  await page.getByRole("textbox", {name: "Search tournaments"}).fill("kickoff");
  await expect(page.getByRole("heading", {name: "No results found"})).toBeVisible();
  await expect(page).toHaveURL(/tournament=kickoff/);
  expect(requests.every(search => !/event=|date_from=|date_to=|=(&|$)/.test(search)), requests.join(" ")).toBe(true);
});

test("the player list filters by season and shows a dash where no map has the statistic", async ({page}) => {
  await page.goto("/players");
  const sparse = page.getByRole("row").filter({hasText: "Example 9"});
  await expect(sparse.getByRole("cell").nth(1)).toHaveText("3");
  await expect(sparse.getByRole("cell").nth(3)).toHaveText("—");
  await expect(sparse.getByRole("cell").nth(4)).toHaveText("—");
  const request = page.waitForRequest(request => new URL(request.url()).searchParams.get("season") === "2026" && request.url().includes("/api/players?"));
  await page.getByRole("combobox", {name: "Filter by season"}).selectOption("2026");
  await request;
  await expect(page).toHaveURL(/season=2026/);
  await expect(sparse.getByRole("cell").nth(1)).toHaveText("1");
  await page.getByRole("combobox", {name: "Filter by season"}).selectOption("2021");
  await expect(page.getByRole("heading", {name: "No results found"})).toBeVisible();
  await page.goto("/players/8428");
  await expect(page.locator(".stat-card").filter({hasText: "Average ACS"}).locator("strong")).toHaveText("—");
  await expect(page.locator(".stat-card").filter({hasText: "Average ACS"})).toContainText("Not recorded for these maps");
});

test("a scoreboard gap is a dash and the parts that could not be scored are named", async ({page}) => {
  await page.goto("/matches/60896?player=8428");
  await expect(page.getByRole("heading", {name: "Haven / Match analysis"})).toBeVisible();
  await expect(page.locator(".page-heading")).toContainText("2026 · Fixture Kickoff · Playoffs · Grand Final · Map 3");
  const row = page.getByRole("row").filter({hasText: "Example 9"});
  await expect(row.getByRole("cell").nth(2)).toHaveText("—");
  await expect(row.getByRole("cell").nth(3)).toHaveText("—");
  await expect(row.getByRole("cell").nth(4)).toHaveText("— / —");
  const index = page.getByRole("heading", {name: "Contextual performance", exact: true}).locator("xpath=ancestor::section");
  await expect(index.locator(".components-list > div")).toHaveCount(2);
  await expect(index).toContainText("Not scored for this map: openings, damage, objectives, and clutches.");
  await expect(index).toContainText("so the index uses the 2 parts above");
  const estimate = page.getByRole("heading", {name: "What shaped the model estimate"}).locator("xpath=ancestor::section");
  await expect(estimate).toContainText("This estimate was made with less information: this map’s scoreboard lacks 6 of the statistics the model uses.");
  await expect(estimate.locator(".chart")).toContainText("FKPR missing");
  await expect(estimate.locator(".chart")).not.toContainText("missingindicator");
  const peers = page.getByRole("heading", {name: "Observed performance and peer references"}).locator("xpath=ancestor::section");
  await expect(peers.getByRole("row").filter({hasText: "Openings"}).getByRole("cell").nth(1)).toHaveText("—");
  await expect(peers.getByText(/Experimental ranges are unavailable/)).toBeVisible();
  await page.getByRole("combobox", {name: "Select player for breakdown"}).selectOption("8427");
  await expect(estimate).toContainText("This estimate was made with less information: the agent is newer than the seasons the model was trained on.");
  await expect(index.locator(".components-list > div")).toHaveCount(6);
  await expect(index).not.toContainText("Not scored");
  await page.getByRole("combobox", {name: "Select player for breakdown"}).selectOption("8419");
  await expect(estimate).not.toContainText("less information");
});

test("rounds show both buys when there is economy, and nothing when there is not", async ({page}) => {
  await page.goto("/matches/60896?round=2");
  const facts = page.locator(".round-facts");
  await expect(facts.locator("div").filter({hasText: "Example One buy"}).locator("dd")).toContainText("Full buy");
  await expect(facts.locator("div").filter({hasText: "Example Two buy"}).locator("dd")).toContainText("Semi-eco");
  await expect(facts.locator("div").filter({hasText: "Example One buy"}).locator("dd")).toContainText("Loadout 21,400 · 3,200 credits left");
  // Round 26 is overtime with economy; round 28 is overtime without it.
  const overtime = page.getByRole("group", {name: "Overtime"});
  await expect(overtime.getByRole("button")).toHaveCount(4);
  await overtime.getByRole("button", {name: /^Round 26:/}).click();
  await expect(facts.locator("div").filter({hasText: "Team 1 side"}).locator("dd")).toHaveText("defend");
  await expect(facts.getByText("Example One buy", {exact: true})).toBeVisible();
  await overtime.getByRole("button", {name: /^Round 28:/}).click();
  await expect(page.getByRole("heading", {name: "ROUND 28", exact: true})).toBeVisible();
  await expect(facts.locator("div").filter({hasText: "Team 1 side"}).locator("dd")).toHaveText("defend");
  await expect(facts.locator("div")).toHaveCount(4);
  await expect(facts).not.toContainText(/buy|eco/i);
  await expect(page.locator("main")).not.toContainText("Unknown");
});

test("the player trend is in order of play and names the season and tournament", async ({page, isMobile}) => {
  await page.goto("/players/8419");
  const card = page.getByRole("heading", {name: "Performance in order of play"}).locator("xpath=ancestor::section");
  await expect(card).toContainText("Latest 200 maps, oldest to newest");
  const chart = card.getByRole("img", {name: "Context index trend across 3 observations"});
  await expect(chart.locator(".recharts-area-curve")).toHaveCount(1);
  await expect(page.locator("main")).not.toContainText(/map_sequence|sequence/i);
  if (!isMobile) {
    const box = (await chart.boundingBox())!;
    await page.mouse.move(box.x + box.width - 20, box.y + box.height / 2);
    await expect(chart.locator(".recharts-tooltip-wrapper")).toContainText("Map 3 of 3 · 2026 · Fixture Kickoff · Haven · jett");
  }
  const history = page.getByRole("heading", {name: "Match history"}).locator("xpath=ancestor::section");
  await expect(history.getByRole("row").nth(1)).toContainText("Fixture Kickoff");
  await expect(history.getByRole("row").nth(1)).toContainText("2026 · Playoffs · Grand Final · Example One");
});

test("the coach groups history by season and tournament and names what it could not assess", async ({page}) => {
  await page.goto("/coach?player=8428&game=60896");
  const match = page.getByRole("combobox", {name: "Select a match"});
  await expect(match).toBeEnabled();
  expect(await match.locator("optgroup").evaluateAll(groups => groups.map(group => (group as HTMLOptGroupElement).label))).toEqual(["2026 · Fixture Kickoff", "2025 · Fixture Masters"]);
  await expect(match.locator("option:checked")).toHaveText("Haven · Playoffs · Grand Final · sage");
  await page.getByRole("button", {name: "Analyze performance"}).click();
  await expect(page.getByText("PERFORMANCE REVIEW", {exact: true})).toBeVisible();
  const notAssessed = page.locator(".coach-report .stat-card").filter({hasText: "Not assessed"});
  await expect(notAssessed.locator("strong")).toHaveText("4 parts");
  await expect(notAssessed).toContainText("No openings, damage, objectives, and clutches statistics on this map’s scoreboard. Left out, not counted as zero.");
  await expect(page.locator(".evidence-card")).toHaveCount(2);
  await page.goto("/coach?player=8419&game=60894");
  await page.getByRole("button", {name: "Analyze performance"}).click();
  await expect(page.locator(".evidence-card")).toHaveCount(3);
  await expect(page.locator(".coach-report")).not.toContainText("Not assessed");
  await expect(page.locator(".evidence-card").filter({hasText: "Openings"})).toContainText("1 earlier game has no openings statistics and was left out of this comparison.");
});

test("the models page takes its seasons and counts from the API", async ({page}) => {
  await page.goto("/models");
  const seasons = page.getByRole("heading", {name: "Seasons used"}).locator("xpath=ancestor::section");
  await expect(seasons.getByRole("row").nth(1)).toContainText("Training2021–2024");
  await expect(seasons.getByRole("row").nth(2)).toContainText("Validation2025");
  await expect(seasons.getByRole("row").nth(3)).toContainText("Test2026");
  await expect(page.getByRole("tabpanel")).toContainText("each team’s loadout value and remaining credits");
  await expect(page.getByRole("tabpanel")).toContainText("2 of 28 test rounds");
  await expect(page.getByRole("tabpanel")).toContainText("Deterministic sample of 30 held-out player records");
  await expect(page.getByRole("tabpanel")).toContainText("The models learn from 2021–2024, are chosen and calibrated on 2025, and are tested once on 2026.");
  await expect(page.getByRole("combobox", {name: "Evaluation slice"}).locator("option")).toHaveText(["Map", "Economy"]);
  await expect(page.getByRole("tabpanel")).not.toContainText(/seed 42|2,000|14–14/);
});

test("the models page names candidates in words, not by their identifiers", async ({page}) => {
  await page.goto("/models");
  const panel = page.getByRole("tabpanel");
  const comparison = page.getByRole("heading", {name: "Validation comparison"}).locator("xpath=ancestor::section");
  await expect(comparison.getByRole("row").nth(1)).toContainText("XGBoost, depth 5 · separate fallback without economy · trained on 2021–2024");
  await expect(comparison.getByRole("row").nth(1)).toContainText("SELECTED");
  await expect(comparison.getByRole("row").nth(2)).toContainText("Logistic regression · one model, economy may be missing · trained on 2023–2024");
  await expect(comparison.getByRole("row").nth(3)).toContainText("Constant prior");
  await expect(page.locator(".stat-card").filter({hasText: "Accuracy"})).toContainText("XGBoost, depth 5 · calibrated");
  await expect(panel).not.toContainText(/economy[_ ](nan|routed)|depth5|__/);
  await page.getByRole("tab", {name: "Postgame player association"}).click();
  await expect(comparison.getByRole("row").nth(1)).toContainText("XGBoost · trained on 2023–2024");
  await expect(comparison.getByRole("row").nth(2)).toContainText("K/D only · trained on 2023–2024");
  // Diagnostic candidates can never be chosen: they are listed with the rest, not ranked.
  await expect(comparison).not.toContainText("Diagnostic");
  const all = page.getByRole("heading", {name: "Predeclared model evaluation"}).locator("xpath=ancestor::section");
  await expect(all).toContainText("Diagnostic: the other nine players only · trained on 2023–2024");
  await expect(panel).not.toContainText(/kd_only|kd only|controls only ·|__/);
});

test("a player's header names the agents played most and counts the rest", async ({page}) => {
  await page.route("**/api/players/8419", async route => {
    const response = await route.fetch();
    const body = await response.json();
    body.data.agents = [{name: "sova", count: 2}, {name: "jett", count: 40}, {name: "omen", count: 1}, {name: "raze", count: 12}, {name: "neon", count: 7}, {name: "sage", count: 1}];
    await route.fulfill({response, json: body});
  });
  await page.goto("/players/8419");
  await expect(page.locator(".page-heading p")).toHaveText("jett · raze · neon · 3 more agents · Professional match archive");
  await page.unroute("**/api/players/8419");
  await page.goto("/players/8420");
  await expect(page.locator(".page-heading p")).toHaveText("sage · Professional match archive");
});

test("agents without a recorded statistic show a dash and stay out of the damage chart", async ({page}) => {
  await page.goto("/agents");
  const row = page.getByRole("row").filter({hasText: "waylay"});
  await expect(row.getByRole("cell").nth(2)).toHaveText("—");
  await expect(row.getByRole("cell").nth(3)).toHaveText("—");
  const damage = page.getByRole("heading", {name: "Damage per round"}).locator("xpath=ancestor::section");
  await expect(damage.locator(".recharts-bar-rectangle")).toHaveCount(2);
});
