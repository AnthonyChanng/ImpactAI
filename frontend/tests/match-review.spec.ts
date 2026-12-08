import { expect, test } from "@playwright/test";

test("an archive result pairs each team with its score and opens the correct match", async ({page, isMobile}) => {
  if (isMobile) await page.setViewportSize({width: 320, height: 740});
  const first = (await (await page.request.get("/api/matches?page=1")).json()).data[0];
  await page.goto("/matches");
  const result = page.getByRole("list", {name: "Matches"}).getByRole("link").first();
  const teams = result.locator(".match-result-teams > div");
  for (const [index, name, score] of [[0, first.team1_name, first.team1_score], [1, first.team2_name, first.team2_score]] as const) {
    await expect(teams.nth(index).locator("span")).toHaveText(name);
    await expect(teams.nth(index).locator("strong")).toHaveText(String(score));
  }
  await expect(result.locator(".match-context")).toContainText(first.tournament_name);
  await expect(result.locator(".match-context")).toContainText(`${first.season} · ${first.stage} · ${first.round_name}`);
  expect(await result.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  if (isMobile) {
    expect((await page.getByLabel("Filter by season").boundingBox())!.width).toBeGreaterThan(140);
    expect((await page.getByLabel("Filter by tournament").boundingBox())!.width).toBeGreaterThan(140);
  }
  await result.click();
  await expect(page).toHaveURL(new RegExp(`/matches/${first.id}$`));
  await expect(page.getByRole("region", {name: "Match score"})).toContainText(first.team1_name);
});

test("keyboard round selection survives reload and Back across halftime", async ({page}) => {
  await page.goto("/matches/60894?player=8419&round=12");
  const first = page.getByRole("group", {name: "First half"}).getByRole("button", {name: /^Round 12:/});
  const second = page.getByRole("group", {name: "Second half"}).getByRole("button", {name: /^Round 13:/});
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await first.press("ArrowRight");
  await expect(second).toBeFocused();
  await expect(page.getByRole("heading", {name: "ROUND 13", exact: true})).toBeVisible();
  await expect(page).toHaveURL(/player=8419&round=13/);
  await page.reload();
  await expect(second).toHaveAttribute("aria-pressed", "true");
  await page.goBack();
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", {name: "Next round", exact: true}).click();
  await expect(second).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", {name: "Previous round", exact: true}).click();
  await expect(first).toHaveAttribute("aria-pressed", "true");
});

test("an unavailable linked round gives a way back to the first round", async ({page}) => {
  await page.goto("/matches/60894?round=900");
  await expect(page.getByText("This round is unavailable for this match.")).toBeVisible();
  await expect(page.getByRole("button", {pressed: true})).toHaveCount(0);
  await page.getByRole("button", {name: "View round 1", exact: true}).click();
  await expect(page.getByRole("heading", {name: "ROUND 1", exact: true})).toBeVisible();
  await expect(page.getByRole("button", {name: "Previous round"})).toBeDisabled();
});

test("scoreboard inspection keeps the round and opens the chosen player's breakdown", async ({page}) => {
  const rows = (await (await page.request.get("/api/matches/60894/players")).json()).data;
  const player = rows.find((row: {player_id: number}) => row.player_id !== 8419);
  await page.goto("/matches/60894?round=2&player=8419");
  await page.getByRole("link", {name: "Scoreboards", exact: true}).click();
  await page.getByRole("button", {name: `Inspect ${player.player_name} in this match`, exact: true}).click();
  await expect(page.getByRole("heading", {name: "Player breakdown"})).toBeFocused();
  await expect(page.getByRole("combobox", {name: "Select player for breakdown"})).toHaveValue(String(player.player_id));
  await expect(page).toHaveURL(new RegExp(`round=2&player=${player.player_id}#player-breakdown$`));
  await page.reload();
  await expect(page.getByRole("link", {name: "Coach", exact: true})).toHaveAttribute("href", `/coach?player=${player.player_id}&game=60894`);
  await expect(page.getByRole("heading", {name: "Player breakdown"})).toBeInViewport();
});
