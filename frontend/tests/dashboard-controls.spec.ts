import { expect, test } from "@playwright/test";

test("a season bar opens that season's matches", async ({page}, testInfo) => {
  await page.goto("/");
  const bars = page.getByRole("list", {name: "Maps per season"}).getByRole("link");
  await expect(bars).toHaveCount(6);
  await page.screenshot({path: testInfo.outputPath("overview.png")});
  await page.getByRole("link", {name: /^2026: 1 map\./}).click();
  await expect(page).toHaveURL(/\/matches\?season=2026$/);
  const season = page.getByRole("combobox", {name: "Filter by season"});
  await expect(season).toHaveValue("2026");
  await expect(page.getByRole("list", {name: "Matches"}).getByRole("link")).toHaveCount(1);
  await page.getByRole("button", {name: "Clear filters"}).click();
  await expect(season).toHaveValue("");
  await expect(page.getByRole("list", {name: "Matches"}).getByRole("link")).toHaveCount(3);
  await page.goBack();
  await expect(season).toHaveValue("2026");
  await page.goBack();
  await expect(bars).toHaveCount(6);
});

test("player filters can be cleared together and restored with Back", async ({page}) => {
  await page.goto("/players?agent=jett&map=Breeze&q=ex&page=2");
  const clear = page.getByRole("button", {name: "Clear filters"});
  await clear.click();
  await expect(page).toHaveURL(/\/players$/);
  await expect(clear).toHaveCount(0);
  await expect(page.getByRole("textbox", {name: "Search players"})).toBeFocused();
  await expect(page.getByRole("combobox", {name: "Filter by map"})).toHaveValue("");
  await page.goBack();
  await expect(page.getByRole("combobox", {name: "Filter by agent"})).toHaveValue("jett");
  await expect(page.getByRole("textbox", {name: "Search players"})).toHaveValue("ex");
});

test("navigation stays accessible at both screen sizes", async ({page, isMobile}) => {
  await page.goto("/");
  const toggle = page.getByRole("button", {name: "Open navigation"});
  if (isMobile) {
    await toggle.click();
    const drawer = page.getByRole("dialog", {name: "Workspace navigation"});
    await expect(drawer.getByRole("link", {name: "Overview", exact: true})).toHaveAttribute("aria-current", "page");
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expect(toggle).toBeFocused();
    await toggle.click();
  } else {
    await expect(toggle).toBeHidden();
  }
  await page.getByRole("navigation", {name: "Main navigation"}).getByRole("link", {name: "Players", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Player explorer"})).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("model tabs switch and restore focus using the keyboard", async ({page}) => {
  await page.goto("/models");
  const round = page.getByRole("tab", {name: "Pre-round outcome"});
  const player = page.getByRole("tab", {name: "Postgame player association"});
  await round.focus();
  await page.keyboard.press("ArrowRight");
  await expect(player).toBeFocused();
  await expect(page.getByRole("tabpanel", {name: "Postgame player association"})).toBeVisible();
  await page.keyboard.press("Home");
  await expect(round).toBeFocused();
  await expect(round).toHaveAttribute("aria-selected", "true");
});

test("the coach keeps the report while browsing older matches", async ({page}) => {
  const players = await (await page.request.get("/api/players?page_size=1")).json();
  const player = players.data[0];
  if (process.env.E2E_DATASET !== "1") {
    const history = await (await page.request.get(`/api/players/${player.id}/matches?page_size=100`)).json();
    const [latest, oldest] = history.data;
    const firstPage = Array.from({length: 100}, (_, i) => i === 0 ? latest : {...latest, game: {...latest.game, id: 70000 + i}});
    await page.route(`**/api/players/${player.id}/matches?**`, route => {
      const older = new URL(route.request().url()).searchParams.get("page") === "2";
      return route.fulfill({json: {data: older ? [oldest] : firstPage, meta: {...history.meta, total: 101, page: older ? 2 : 1}}});
    });
  }
  await page.goto(`/coach?player=${player.id}&q=${encodeURIComponent(player.name)}`);
  const matches = page.getByRole("combobox", {name: "Select a match"});
  await expect(matches).toBeEnabled();
  const latestGame = await matches.inputValue();
  const analyze = page.getByRole("button", {name: "Analyze performance"});
  const source = page.getByRole("link", {name: "Source match"});
  await analyze.click();
  await expect(source).toHaveAttribute("href", `/matches/${latestGame}?player=${player.id}`);
  await page.locator(".coach-player-list button[aria-pressed=true]").click();
  await page.getByRole("button", {name: "Older matches"}).click();
  await expect(page).toHaveURL(/page=2/);
  await expect(page.getByRole("group", {name: "Match history pages"})).toContainText("101–");
  await expect(matches).toBeEnabled();
  await expect(matches).toHaveValue(latestGame);
  await expect(source).toHaveAttribute("href", `/matches/${latestGame}?player=${player.id}`);
  const olderGame = await matches.locator("optgroup option").first().getAttribute("value");
  expect(olderGame).not.toBe(latestGame);
  await matches.selectOption(olderGame!);
  await expect(source).toHaveCount(0);
  await analyze.click();
  await expect(source).toHaveAttribute("href", `/matches/${olderGame}?player=${player.id}`);
});
