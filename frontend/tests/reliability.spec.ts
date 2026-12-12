import { test, expect } from "@playwright/test";

const playerName = "Example Player";

test("scoreboard links retain the match being reviewed", async ({page}) => {
  const gameId = 60895;
  await page.goto(`/matches/${gameId}?player=8419`);
  const profile = page.locator(".identity").filter({hasText: playerName});
  await expect(profile).toHaveAttribute("href", `/players/8419?game=${gameId}`);
  await profile.click();
  await expect(page.getByRole("link", {name: "Full match", exact: true})).toHaveAttribute("href", `/matches/${gameId}?player=8419`);
  await expect(page.getByRole("link", {name: "Open AI Coach"})).toHaveAttribute("href", `/coach?player=8419&game=${gameId}`);
});

test("an invalid player link never substitutes another player's analysis", async ({page}) => {
  await page.goto("/matches/60894?player=99999999");
  await expect(page.getByText("The selected player is not in this match. Choose a player below.")).toBeVisible();
  await expect(page.getByRole("heading", {name: "Contextual performance", exact: true})).toHaveCount(0);
  await page.getByRole("combobox", {name: "Select player for breakdown"}).selectOption("8419");
  await expect(page.getByRole("heading", {name: "Contextual performance", exact: true})).toBeVisible();
  await expect(page.getByRole("link", {name: "Coach", exact: true})).toHaveAttribute("href", "/coach?player=8419&game=60894");
});

test("an out-of-range page returns to available results in one click", async ({page}) => {
  await page.goto(`/players?q=${encodeURIComponent(playerName)}&page=9999`);
  await expect(page.getByRole("heading", {name: "No results found"})).toBeVisible();
  await page.getByRole("button", {name: "Previous", exact: true}).click();
  await expect(page).not.toHaveURL(/[?&]page=/);
  await expect(page.getByRole("textbox", {name: "Search players"})).toHaveValue(playerName);
  await expect(page.getByRole("link", {name: `View ${playerName}`, exact: true})).toBeVisible();
  await page.goto(`/players?q=${encodeURIComponent(playerName)}&page=2147483648`);
  await expect(page.getByRole("link", {name: `View ${playerName}`, exact: true})).toBeVisible();
});

test("coaching recovers from a non-JSON gateway response", async ({page}) => {
  await page.route("**/api/analysis/coach", route => route.fulfill({status: 502, contentType: "text/html", body: "Bad Gateway"}), {times: 1});
  await page.goto("/coach?player=8419&game=60894");
  await page.getByRole("button", {name: "Analyze performance"}).click();
  await expect(page.getByRole("alert").filter({hasText: "Data is unavailable"})).toContainText("Unable to load data. Please retry.");
  await page.getByRole("button", {name: "Retry", exact: true}).click();
  await expect(page.getByRole("link", {name: "Source match"})).toHaveAttribute("href", "/matches/60894?player=8419");
});

test("coaching rejects an unexpected successful response", async ({page}) => {
  await page.route("**/api/analysis/coach", route => route.fulfill({json: {data: null, meta: {}}}), {times: 1});
  await page.goto("/coach?player=8419&game=60894");
  await page.getByRole("button", {name: "Analyze performance"}).click();
  await expect(page.getByRole("alert").filter({hasText: "Data is unavailable"})).toContainText("Unexpected data response. Please retry.");
  await page.getByRole("button", {name: "Retry", exact: true}).click();
  await expect(page.getByText("PERFORMANCE REVIEW", {exact: true})).toBeVisible();
});

test("coaching rejects incomplete or unrelated evidence and can be retried", async ({page}) => {
  let attempts = 0;
  await page.route("**/api/analysis/coach", async route => {
    const response = await route.fetch();
    const report = await response.json();
    if (++attempts === 1) delete report.data.evidence[0].source;
    else report.data.evidence[0].source.game_id++;
    await route.fulfill({response, json: report});
  }, {times: 2});
  await page.goto("/coach?player=8419&game=60894");
  const error = page.getByRole("alert").filter({hasText: "Unexpected coaching response"});
  await page.getByRole("button", {name: "Analyze performance"}).click();
  await expect(error).toBeVisible();
  await error.getByRole("button", {name: "Retry"}).click();
  await expect(error).toBeVisible();
  await error.getByRole("button", {name: "Retry"}).click();
  await expect(page.getByRole("link", {name: "Source match"})).toHaveAttribute("href", "/matches/60894?player=8419");
});

// A request belongs to the performance it was made for. Choosing another player takes that
// page away, and the request still waiting has to be aborted with it.
test("choosing another player aborts the coaching request still in flight", async ({page}) => {
  const aborted = page.waitForEvent("requestfailed", {predicate: request => request.url().endsWith("/api/analysis/coach"), timeout: 10000});
  // Never answered, as while a sleeping API wakes.
  await page.route("**/api/analysis/coach", () => {});
  await page.goto("/coach?player=8419&game=60894");
  await page.getByRole("button", {name: "Analyze performance"}).click();
  await expect(page.getByRole("button", {name: "Preparing evidence…"})).toBeDisabled();
  await page.getByRole("button", {name: /^Example 1 /}).click();
  expect((await aborted).failure()?.errorText).toBe("net::ERR_ABORTED");
  await expect(page.getByRole("button", {name: "Analyze performance"})).toBeEnabled();
});

test("a slow API shows one waiting line, keeps waiting, and clears it when the data arrives", async ({page}) => {
  await page.clock.install();
  let release: () => void = () => {};
  const gate = new Promise<void>(resolve => {release = resolve;});
  // The fixture's answer to the player list is held back, as a sleeping API's would be.
  await page.route("**/api/players?**", async route => {
    await gate;
    await route.continue();
  }, {times: 1});
  await page.goto("/players");
  const loading = page.getByRole("status").filter({hasText: "Loading historical analysis"});
  const notice = page.getByText("The API is starting up. On the hosted demo this can take up to a minute");
  try {
    await expect(loading).toBeVisible();
    await page.clock.fastForward(3000);
    await expect(notice).toHaveCount(0);
    await page.clock.fastForward(1500);
    await expect(notice).toBeVisible();
    // It adds a line; the page's own loading state stays.
    await expect(loading).toBeVisible();
    // A minute later the request is still waiting, with no error.
    await page.clock.fastForward(60000);
    await expect(notice).toHaveCount(1);
    await expect(page.getByRole("alert").filter({hasText: "Data is unavailable"})).toHaveCount(0);
  } finally {
    release();
  }
  await expect(page.getByRole("link", {name: `View ${playerName}`, exact: true})).toBeVisible();
  await expect(notice).toHaveCount(0);
});

test("a stalled coaching request times out and can be retried", async ({page}) => {
  await page.clock.install();
  let release: () => void = () => {};
  const gate = new Promise<void>(resolve => {release = resolve;});
  await page.route("**/api/analysis/coach", async route => {
    await gate;
    await route.abort();
  }, {times: 1});
  await page.goto(`/coach?player=8419&game=60894&q=${encodeURIComponent(playerName)}`);
  // Advance the clock only after the independent player and history requests have completed.
  await expect(page.getByRole("button", {name: new RegExp(playerName)})).toBeVisible();
  await expect(page.getByRole("combobox", {name: "Select a match"})).toBeEnabled();
  const request = page.waitForRequest("**/api/analysis/coach");
  await page.getByRole("button", {name: "Analyze performance"}).click();
  await request;
  try {
    await page.clock.fastForward(91000);
    await expect(page.getByRole("alert").filter({hasText: "Data is unavailable"})).toContainText("Request timed out. Please retry.");
  } finally {
    release();
  }
  await page.getByRole("button", {name: "Retry", exact: true}).click();
  await expect(page.getByText("PERFORMANCE REVIEW", {exact: true})).toBeVisible();
});
