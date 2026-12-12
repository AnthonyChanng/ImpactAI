import { test, expect, type APIRequestContext } from "@playwright/test";

// What a search engine is told. Each check reads the HTML the server sends, before any script
// has run, because that is what a crawler is given first. The address and the ownership code
// are the two settings playwright.config.ts starts the server with, not the hosted site's, so
// a pass also shows that every address the pages give follows the SITE_URL setting.
const SITE = "https://site.test";
const OWNERSHIP_CODE = "test-ownership-code";

async function sent(request: APIRequestContext, path: string) {
  const response = await request.get(path);
  const html = await response.text();
  const head = html.slice(0, html.indexOf("</head>"));
  const one = (pattern: RegExp) => head.match(pattern)?.[1];
  return {
    status: response.status(), html, head,
    title: one(/<title>([^<]*)<\/title>/),
    description: one(/<meta name="description" content="([^"]*)"/),
    canonical: one(/<link rel="canonical" href="([^"]*)"/),
    previewAddress: one(/<meta property="og:url" content="([^"]*)"/),
    robots: one(/<meta name="robots" content="([^"]*)"/),
  };
}

// The address requested, and the page it is a view of. A query string selects a filter or a
// record inside a page; it does not make another page.
const pages = [
  ["/", ""],
  ["/players", "/players"],
  ["/players?agent=jett&page=2", "/players"],
  ["/players/8419", "/players/8419"],
  ["/players/8419?game=60894", "/players/8419"],
  ["/matches", "/matches"],
  ["/matches/60894?player=8419", "/matches/60894"],
  ["/agents", "/agents"],
  ["/models", "/models"],
  ["/coach?player=8419&game=60894", "/coach"],
];

test("every page names itself: its own title, description and canonical address", async ({request}) => {
  const titles = new Map<string, string>(), descriptions = new Map<string, string>();
  for (const [path, own] of pages) {
    const page = await sent(request, path);
    expect(page.status, path).toBe(200);
    expect(page.canonical, path).toBe(SITE + own);
    expect(page.previewAddress, path).toBe(SITE + own);
    expect(page.robots, path).toBeUndefined();
    expect(page.title, path).toContain("ImpactAI");
    expect(page.description?.length, path).toBeGreaterThan(80);
    expect(page.description?.length, path).toBeLessThanOrEqual(160);
    // Two addresses share a title or a description only when they are views of one page.
    for (const [seen, text] of [[titles, page.title], [descriptions, page.description]] as const) {
      expect(seen.get(text!) ?? own, `${path}: ${text}`).toBe(own);
      seen.set(text!, own);
    }
  }
  expect((await sent(request, "/")).title).toMatch(/VALORANT.*VCT/);
});

test("a page that does not exist asks not to be indexed and claims no address", async ({request}) => {
  const missing = await sent(request, "/no-such-page");
  expect(missing.status).toBe(404);
  expect(missing.robots).toBe("noindex");
  expect(missing.canonical).toBeUndefined();
});

test("robots.txt closes nothing and names the sitemap", async ({request}) => {
  const robots = await (await request.get("/robots.txt")).text();
  expect(robots).toContain("User-Agent: *\nAllow: /\n");
  // A crawler that renders a page fetches its data from /api, so /api must stay open.
  expect(robots).not.toContain("Disallow");
  expect(robots).toContain(`Sitemap: ${SITE}/sitemap.xml`);
});

test("the sitemap lists exactly the pages the navigation links to", async ({page, request}) => {
  const sitemap = await (await request.get("/sitemap.xml")).text();
  const listed = [...sitemap.matchAll(/<loc>([^<]*)<\/loc>/g)].map(match => match[1]);
  await page.goto("/");
  // By selector, not by role: on a phone the navigation is in a closed drawer, and a role
  // query leaves hidden elements out.
  const linked = await page.locator('nav[aria-label="Main navigation"]').first().locator("a").evaluateAll(links => links.map(link => link.getAttribute("href")));
  expect(linked.length).toBeGreaterThan(1);
  expect(listed.sort()).toEqual(linked.map(href => SITE + href).sort());
});

test("the home page gives the site's name as structured data, and an icon", async ({request}) => {
  const home = await sent(request, "/");
  const data = JSON.parse(home.html.match(/<script type="application\/ld\+json">(.*?)<\/script>/s)![1]);
  expect(data).toMatchObject({"@type": "WebSite", name: "ImpactAI", url: `${SITE}/`});
  expect(home.head).toMatch(/property="og:site_name" content="ImpactAI"/);
  const icon = home.head.match(/<link rel="icon" href="([^"]*)"/)![1];
  const image = await request.get(icon);
  expect(image.status()).toBe(200);
  expect(image.headers()["content-type"]).toContain("image/svg+xml");
});

test("the home page carries the code that proves to Google who owns the site", async ({request}) => {
  const home = await sent(request, "/");
  expect(home.head).toContain(`<meta name="google-site-verification" content="${OWNERSHIP_CODE}"`);
});

// The other way to prove it, and the one the hosted site uses: a file from Google Search
// Console, kept in public/. Google reads it again from time to time, so it has to stay.
test("the ownership file from Google is served at the top of the site as it was given", async ({request}) => {
  const file = await request.get("/google4205d311f6f845f5.html");
  expect(file.status()).toBe(200);
  expect(await file.text()).toBe("google-site-verification: google4205d311f6f845f5.html");
});
