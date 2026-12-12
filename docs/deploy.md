# Deploying the demo

[Back to the project](../README.md) · [Development guide](development.md)

This guide puts the project on three free services: the database on Neon, the API on Render and
the dashboard on Vercel. It is written for someone doing this for the first time, in the order
the steps have to happen.

**Status: deployed on 2026-12-09** at <https://impactai-hazel.vercel.app>, with the API at
<https://impactai-api.onrender.com>. The database is a Neon project in AWS US East (N. Virginia)
running PostgreSQL 18, and the API runs in Render's `virginia` region. That deployment was made
through each host's API and command-line tool, not through the dashboards, so the dashboard
steps below are still described from each host's documentation and have not been clicked
through; a menu may be named differently when you get there. The commands were first run on the
development machine against a local PostgreSQL 17. Sent from that machine to Neon, the first
import took 86.2 s (the second was not timed), and the database measured 880,238,592 bytes.
Words in CAPITALS are
values a host gives you. The measurements are in the
[results log](results.md#deployment-preparation-2026-12-08).

## What runs where

| Part | Host and plan | What it gets |
|---|---|---|
| Database | Neon, free | The schema and the data, sent from your machine by the migration and the importer |
| API | Render, free web service | An image built from [`backend/Dockerfile`](../backend/Dockerfile). The model files are in the repository, in [`deploy/model/`](../deploy/model/README.md). The database address is typed into Render |
| Dashboard | Vercel, Hobby | The `frontend/` directory. It forwards every `/api/*` request to the API |

A visitor's browser only ever talks to Vercel. Vercel serves the pages itself, and passes
requests for data to the API on Render, which reads them from Neon. Vercel keeps a copy of each
answer for a day, so most page loads never reach Render or Neon.

## Before you start

- **A machine where the project already runs.** Follow "Run locally" in the
  [README](../README.md#run-locally) as far as training. You need the built tables in
  `data/normalized/` and the trained version in `ml/artifacts/v1-4755c6c4a49d/`, with its
  prediction files. The import runs from this machine and not on the host: importing needed up
  to 2.7 GB of memory here (2,730,707,752 bytes), and the free API host has 512 MB.
- **The code on GitHub**, on the branch you want to deploy, including `render.yaml` and
  `deploy/model/`. Render and Vercel both build from a GitHub repository.
- **Accounts** at Neon, Render and Vercel. The free plan of each is what this guide assumes.

### Regions

Put the database and the API in the same area. The API asks the database several questions for
one request, and each one pays the distance between them. [`render.yaml`](../render.yaml) says
`region: virginia`; Render's other regions are `oregon`, `ohio`, `frankfurt` and `singapore`.
Either create the Neon project in the region that matches, or change that line to the Render
region nearest your Neon project **before** you create the service: Render does not let you
change a service's region afterwards. Where Vercel runs matters less: it answers from the copy
nearest the visitor.

## 1. Neon: create the database

1. Create a project. Choose PostgreSQL 17 and the region you decided on.
2. Open the project's connection details and copy the **direct** connection string, not the
   pooled one. Neon offers both; the pooled one has `-pooler` in its host name.
3. Change the start of the string from `postgresql://` to `postgresql+psycopg://`. That names
   the driver this project uses. Leave everything else as Neon wrote it, including what follows
   the `?`.

```bash
export DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require'
```

**Why the direct string.** The pooled address puts a pooler (PgBouncer, in transaction mode)
between the client and the database. A client then keeps one database connection only for the
length of a transaction, and nothing set for a session carries over to the next one. Neon's
documentation says to use the direct string for schema migrations, which is what the first
command of the next step is. The driver, psycopg, also prepares a statement on the server once
it has sent it a few times, and a prepared statement belongs to one database connection. Neon's
pooler supports the kind of prepared statement a driver makes, so that alone should not break,
but it is one more part between the API and its data that has to behave. A pooler earns its
place when an application opens many short-lived connections. This API is one process with a
small set of connections of its own, so it gains nothing from one.

**Check.** This connects and prints the server's version:

```bash
python -c "from sqlalchemy import create_engine, text; import os; print(create_engine(os.environ['DATABASE_URL']).connect().execute(text('select version()')).scalar())"
```

It should print a line that starts with `PostgreSQL 17`.

## 2. Create the tables and import, from your machine

Run these from the repository root, in the virtual environment, with `DATABASE_URL` still set
to the Neon address:

```bash
alembic upgrade head
python -m scripts.import_data --observations data/normalized
python -m scripts.import_data --version v1-4755c6c4a49d
```

The first creates the tables. The second sends the dataset: 27,380 maps and their rounds and
player rows. The third sends the model version's predictions and the per-player summaries made
from them.

The last command has no `--activate`. Activation writes `current.json` into the artifact
directory on your machine, and the host never sees that file. The hosted API reads
`deploy/model/current.json`, which is already committed and names this version.

**What to expect.** The importer sends rows in batches of 5,000, and each of the two imports is
one transaction. On the development machine, with the database on the same machine, they took
45.8 s and 67.6 to 95.8 s. Across the internet they will take longer; that has not been
measured. Keep the machine awake. If the connection drops, nothing has been stored, and you can
run the same command again. Running a finished import again changes nothing: it prints
`Verified import: v1-4755c6c4a49d`.

**Check the contents.** Run this SQL in Neon's SQL editor, or with `psql` if you have it. The
`psql` form takes Neon's string as Neon wrote it, without `+psycopg`:

```bash
psql "postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require" -Atc "select count(*) from games; select count(*) from impact_predictions; select pg_size_pretty(pg_database_size(current_database()))"
```

It should print `27380`, `273800` and a size near `839 MB` (PostgreSQL counts in units of 1,024;
the size was 880,088,755 bytes here).

**Check the API against it.** This is the most useful check before Render is involved. It
starts the API on your machine with the same model files the host will use, reading the Neon
database:

```bash
ARTIFACT_DIR=deploy/model uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
curl -s http://127.0.0.1:8000/ready
```

The answer should contain `"status":"ready"`, the row counts, and
`"model_version":"v1-4755c6c4a49d"`. A 503 says what is missing. Stop the API with Ctrl-C.

## 3. Render: the API

1. Open [`render.yaml`](../render.yaml). Set `region` as decided above. Commit and push if you
   changed it.
2. In Render, create a new **Blueprint** and connect the GitHub repository and the branch to
   deploy. Render reads `render.yaml` and proposes one web service, `impactai-api`, on the free
   plan. The file names no branch, so the service follows the branch the Blueprint was created
   from, and deploys again on each commit to it.
3. Render asks for one value, `DATABASE_URL`. Paste the same value you exported in step 1, in
   the `postgresql+psycopg://` form. Render asks only now, while the Blueprint is being created.
   To change the value later, edit it in the service's environment settings.
4. Create the service. Render builds the image, which installs the Python packages, and starts
   it.

The file sets the other values. You do not type them, but this is what they do:

| Setting | Value | Effect |
|---|---|---|
| `ARTIFACT_DIR` | `/app/deploy/model` | The API serves the model version committed in `deploy/model/` |
| `CDN_CACHE_SECONDS` | `86400` | Successful `GET /api/*` answers carry headers that let Vercel keep them for a day and a browser for a minute |
| `STORE_COACH_REPORTS` | `false` | A coaching report is computed and returned, and nothing is written to the database |
| `RATE_LIMIT_CLIENT_READS`, `RATE_LIMIT_TOTAL_READS` | `120`, `300` | `GET` requests under `/api` allowed in 60 seconds: from one caller address, and from all callers together |
| `RATE_LIMIT_CLIENT_COMPUTE`, `RATE_LIMIT_TOTAL_COMPUTE` | `20`, `60` | The same for the two `POST` endpoints, which run a model on every call |

One more value is typed in like `DATABASE_URL` and never committed: `ORIGIN_SECRET`. Add it
after the dashboard is deployed; see [origin secret](#origin-secret).
| `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` | `1` | The math libraries use one thread instead of one per CPU the machine reports. The API predicts one row at a time and has a tenth of a CPU |
| `healthCheckPath` | `/health` | Render treats the service as up when `/health` answers |

Render also sets `PORT`, and the image listens on it.

**Check.** Replace `API_HOST` with the address Render shows for the service:

```bash
curl -s https://API_HOST/health
curl -s https://API_HOST/ready
curl -s -o /dev/null -D - https://API_HOST/api/overview
```

- `/health` should contain `"status":"ok","models_loaded":true`.
- `/ready` should contain `"status":"ready"` and `"model_version":"v1-4755c6c4a49d"`.
- The third command prints only the headers. They should include
  `cache-control: public, max-age=60` and `cdn-cache-control: max-age=86400`.

If something is wrong:

| What you see | What it means |
|---|---|
| `/ready` answers 503, "Active model predictions are not imported" | The database does not hold the version that `deploy/model/current.json` names. Run the third command of step 2 |
| `/ready` answers 503, "Import incomplete for active model" | An import did not finish. Run the commands of step 2 again |
| The service does not start, and its log says "Artifact checksum mismatch" | A file in `deploy/model/` differs from its manifest. Export it again (see [releasing a version](#6-releasing-a-new-model-version)) |
| The service does not start, and its log shows a connection error | `DATABASE_URL` is wrong. Compare it with the one that worked in step 2 |

## 4. Vercel: the dashboard

1. In Vercel, add a new project and import the same GitHub repository.
2. Set **Root Directory** to `frontend`. Vercel should recognise Next.js.
3. Add one environment variable: `BACKEND_URL`, with the value `https://API_HOST`. No slash at
   the end and no `/api`.
4. Deploy.

`BACKEND_URL` is read **when the dashboard is built**, not when it runs: the address is written
into the build. If you change it later, redeploy the project for the change to take effect.

**Check.** Replace `SITE_HOST` with the address Vercel gives the project:

```bash
curl -s https://SITE_HOST/api/overview
curl -s -o /dev/null -D - https://SITE_HOST/api/overview
```

The first should print the same JSON as the API does directly. Run the second twice and look
for the `x-vercel-cache` header: `MISS` the first time, `HIT` once Vercel has kept the answer.
Then open the site in a browser and visit the players list, one player and one match.

Vercel keeps answers from another server this way for projects created on or after 6 April
2026. An older project needs the setting turned on, as Vercel's page on rewrites explains.

## 5. What a visitor sees after a quiet period

Render stops the API after 15 minutes without a request, and its documentation says starting it
again takes about a minute. The API's own start is part of that wait. In a 512 MB container
held to a tenth of a CPU on the development machine it took 43 to 47 seconds in four starts;
an earlier image once took 98. Neon suspends the database after five minutes without a
connection and wakes it on the next one.

**The API is kept awake.** An uptime monitor (UptimeRobot, free plan) requests
`https://API_HOST/health` every five minutes, so the 15 minutes never pass and a visitor
normally finds the API running. `/health` asks the database nothing, so the monitor does not
keep Neon awake: the database still sleeps when no visitor is reading data, and the first data
request after that took 1.37 s here. The monitor also emails the account's owner when
`/health` stops answering. Point it at `/health` and nothing else: `/ready` and everything
under `/api` query the database and would keep it awake all month.

A scheduled GitHub Actions workflow was tried first and removed: in the 60 minutes after it
was pushed GitHub started no scheduled run, and the API slept in that time.

Without the monitor, or while it is paused, this is what a visitor sees:

- The page's frame, navigation and headings appear at once. Vercel serves them without the API.
- Data that Vercel has kept appears at once as well, and the API stays asleep. That covers any
  address someone asked for in the last day on the current deployment.
- Data that Vercel does not have makes it call the API, which has to start. After four seconds
  the page shows one line: "The API is starting up. On the hosted demo this can take up to a
  minute; the page will finish loading by itself." The page's own loading state stays where it
  is. When the data arrives the line goes away.
- If no answer has come after 90 seconds, the page shows "Request timed out. Please retry."
  with its retry control. Vercel itself waits up to 120 seconds for the API.
- The coach page and the round estimate send a `POST`. Those are never kept by Vercel, so they
  always need the API awake.

To see it yourself, pause the monitor, leave the site alone for 20 minutes and open a
player page nobody has opened that day.

The API recovers by itself from a database that has gone to sleep: before each use it tests the
connection and replaces one the server has closed, and it retires connections after four
minutes. This was tested by restarting the local database under a running API, and by
restarting and by stopping a database container under the API's container.

## 6. Releasing a new model version

A second version does not fit beside the first. The database is 880 MB with one version, of
which the version's predictions and summaries are about 573 MB, and Neon's free plan allows
1 GB per project. The importer has no command that removes a version. So on the free plan a
release goes into a new Neon project, and the old one is deleted afterwards.

1. Train and evaluate the new version on your machine
   ([development guide](development.md#4-train)). It gets a new name, here `NEW_VERSION`.
2. Create a second Neon project and repeat steps 1 and 2 of this guide for it, with
   `--version NEW_VERSION`. The live site keeps running on the old project meanwhile.
3. Export the new version's serving files:

   ```bash
   python -m scripts.export_serving_model --version NEW_VERSION --output deploy/model
   ```

   This writes `deploy/model/NEW_VERSION/` and points `deploy/model/current.json` at it. The
   command lists any other version directory still there. Delete the old one, update the table
   in `deploy/model/README.md`, and commit.
4. In Render, change `DATABASE_URL` to the new project's string and let Render deploy with it.
   Then push the commit, which makes Render deploy again. Between the two the API answers 503,
   because the version it names is not in the database it is connected to. A 503 is never kept by Vercel, and answers
   Vercel already holds keep being served.
5. Run the checks of step 3. `/ready` should name `NEW_VERSION`.
6. Vercel still holds answers computed from the old version, for up to a day. Clear them: in
   the Vercel project open **CDN**, then **Caches**, and under **Purge cache** enter `*` to
   purge the whole project. Redeploying the dashboard has the same effect, because each
   deployment has its own cache. A browser holds an answer for one minute.
7. When you are satisfied, delete the old Neon project. Until then, going back is the same
   steps in reverse: the old connection string and the previous commit.

## Request limits

The API refuses requests past four limits, each a count in a window of 60 seconds. Reads are
`GET` requests under `/api`; compute is `POST /api/analysis/round` and `POST /api/analysis/coach`.

| | One caller address | All callers together |
|---|---|---|
| Reads | 120 | 300 |
| Compute | 20 | 60 |

A refused request gets status 429, a `Retry-After` header with the seconds left in the window,
and the message "Too many requests. Try again in N seconds.", which the dashboard shows in
place of the data. `/health` and `/ready` are never limited, so Render's health check always
gets through.

The totals follow from the host's tenth of a CPU. In a container held to that on the
development machine, a round estimate took about 0.5 s and a season's players about 0.1 s, so
the API can finish about 120 estimates or 600 reads in a minute; the totals are half of each.
A visitor rarely comes near the read limit, because Vercel answers repeated `GET` requests from
its own copies and those never reach the API.

The counts are kept in the memory of the API's one process: they start again when the service
restarts or wakes, and a second process or machine would count on its own. The caller's address
is the first entry of `X-Forwarded-For`, which is how the address arrives through Vercel and
Render. Vercel writes that header itself, and with the [origin secret](#origin-secret) set
nothing but Vercel reaches these paths. The limits are off unless the four `RATE_LIMIT_*` settings are set
([`backend/app/core/rate_limit.py`](../backend/app/core/rate_limit.py)).

## Origin secret

The API's Render address is public, and a request sent straight to it would skip Vercel's
copies, pull every byte from Neon and choose its own `X-Forwarded-For`. So the API answers a
request under `/api` only if it carries a secret that Vercel adds.

- [`frontend/vercel.json`](../frontend/vercel.json) forwards `/api/*` to the API and sets the
  `X-Origin-Secret` header from the Vercel project's `ORIGIN_SECRET` environment variable. It
  replaces a header of that name sent by a visitor. The file names the API's address; change
  it there if the service is renamed. On Vercel this file does the forwarding, and
  `BACKEND_URL` is used only where the dashboard runs elsewhere.
- The API compares the header with its own `ORIGIN_SECRET` and answers 403 without a match.
  `/health` and `/ready` need no header, so Render's health check and a wake-up call work.

To set it up, in this order, so the site keeps working throughout:

1. Make a value: `openssl rand -hex 32`.
2. Add it to the Vercel project as `ORIGIN_SECRET`, for production and preview, and redeploy
   the dashboard. The API does not check yet, so nothing changes for a visitor.
3. Add the same value to the Render service as `ORIGIN_SECRET` and deploy it.

**Check.** A request to the API's address should now be refused and the same request through
the dashboard answered:

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://API_HOST/api/overview     # 403
curl -s -o /dev/null -w "%{http_code}\n" https://SITE_HOST/api/overview    # 200
```

Seen on the hosts on 2026-12-09: 403 for a `GET` and a `POST` sent to the API's address, with
no header and with a wrong one; 200 for both through the dashboard, also when the visitor sent
a wrong `X-Origin-Secret` of their own. A visitor over the compute limit who then sent a
made-up `X-Forwarded-For` through the dashboard was still refused, so Vercel writes that
header itself and the per-caller limits cannot be sidestepped by address.

To change the value, set the new one on Render and on Vercel and redeploy both. Between the
two deploys the dashboard's data requests are refused; pages served from Vercel's copies keep
working. To measure the API directly, as the benchmark does, send the header or clear
`ORIGIN_SECRET` on Render for the run.

## Search engines

A search engine reads the HTML a server sends for a page, and may run the page's scripts to
see the rest. The dashboard tells it these things in that HTML, before any script runs:

- **A title and a description for each page.** The home page's title says what the site is:
  "ImpactAI — VALORANT pro match analytics, VCT 2021–2026". Each section has its own, such as
  "VCT player stats and performance index | ImpactAI". The page of one player or one map has a
  general title ("Player profile | ImpactAI"), because the name is fetched in the browser.
- **One address for each page** (`rel="canonical"`). A filter in the query string, as in
  `/players?agent=jett`, is a view of `/players` and names `/players`. The page of one player
  or one map names itself.
- **`/robots.txt`**, which closes nothing and names the sitemap. `/api` has to stay open: a
  crawler that runs the scripts fetches the page's data from there, and one that is refused
  sees the page without its data.
- **`/sitemap.xml`**, which lists the six pages the navigation links to. The pages of the
  15,452 players and 27,380 maps are left out on purpose, so that a crawler is not invited to
  ask a small API for them all. A crawler can still reach them by following links, and the
  [request limits](#request-limits) apply to it as to any caller.
- **An icon**, `/icon.svg`, and on the home page the site's name as structured data
  (schema.org `WebSite`), which a search engine may show beside a result.

The texts are in [`frontend/lib/site.ts`](../frontend/lib/site.ts) and in the `page.tsx` of
each route. Two settings on the Vercel project change them, and both are optional. Like
`BACKEND_URL` they are read when the dashboard is built, so redeploy after changing one.

| Setting | What it does |
|---|---|
| `SITE_URL` | The address the pages give as their own, in the canonical addresses, `robots.txt` and the sitemap. Without it the pages give `https://impactai-hazel.vercel.app`. Set it if the site moves to another address |
| `GOOGLE_SITE_VERIFICATION` | The code Google Search Console gives a site's owner who chooses its "HTML tag" way. With it set, every page carries a `google-site-verification` tag. The hosted copy does not set it: it proves ownership with a file, as described below |

The address is a setting and not whatever address a request arrived at, because Vercel serves
every deployment at several. A page should give the same one however it was reached. On
2026-12-11 this project's other two addresses answered with a redirect to Vercel's sign-in and
`X-Robots-Tag: noindex`, so a search engine does not list them.

**Check.**

```bash
curl -s https://SITE_HOST/robots.txt
curl -s https://SITE_HOST/sitemap.xml
curl -s "https://SITE_HOST/players?agent=jett" | grep -o '<title>[^<]*</title>\|<link rel="canonical"[^>]*>'
```

The first should allow everything and name the sitemap, the second should list six addresses,
and the third should print the players page's title and `https://SITE_HOST/players`. The
browser tests in [`search-engines.spec.ts`](../frontend/tests/search-engines.spec.ts) check
the same things on every page.

**Telling Google about the site.** Google finds a new site by following a link to it from a
page it already knows. Registering the site is quicker, and shows what Google has read. In
[Google Search Console](https://search.google.com/search-console), signed in as the site's
owner:

1. Add a property of the kind "URL prefix" for `https://SITE_HOST`. The kind "Domain" needs a
   DNS record, which an address under `vercel.app` cannot have.
2. Prove the site is yours in one of two ways, then press Verify. Leave what you used in
   place afterwards: Google reads it again from time to time.
   - **"HTML file"**, the way the hosted copy uses. Download the file Google offers, put it in
     [`frontend/public/`](../frontend/public/), commit and deploy. Next.js serves that folder
     at the top of the site, so the file answers at `https://SITE_HOST/` followed by its name.
   - **"HTML tag"**. Copy the value of the tag's `content`, add it to the Vercel project as
     `GOOGLE_SITE_VERIFICATION`, and redeploy.
3. Under "Sitemaps", submit `sitemap.xml`.
4. With "URL inspection", enter the home page's address and request indexing.

None of this decides where a page appears in the results. That depends on what the page says
about the words searched for, and on which other sites link to it. This project controls the
first and not the second.

## 7. Limits

| Limit | What it means here |
|---|---|
| **Neon storage: 1 GB per project** | The database measured 880,088,755 bytes on the development machine. That leaves little room, and no room for a second model version. Neon's own figure may differ from PostgreSQL's; look at the project's storage after the import. Neon also keeps up to six hours of change history on the free plan, limited to 1 GB per project. How an import of this size counts against that has not been tested |
| **Neon data transfer: 5 GB out per month** | Every answer the API computes pulls rows out of Neon. The day-long copies at Vercel are what keep this low: a repeated page load costs nothing. How many bytes a typical page pulls has not been measured |
| **Neon compute: 100 CU-hours per project per month** | Neon's plans page gives this as 400 hours of its smallest compute. A month has more than 400 hours, so the database must be allowed to sleep. It can: `/health`, which Render's health check and the uptime monitor call, asks the database nothing. Do not point a ping or a monitor at `/ready` or at anything under `/api`: those query the database and would keep it awake all month |
| **Render: sleeps after 15 minutes, about a minute to wake** | A request every five minutes from an uptime monitor keeps it awake; see [section 5](#5-what-a-visitor-sees-after-a-quiet-period) |
| **Render: 750 free instance hours per workspace per month** | A month has at most 744 hours, so one service that never sleeps fits. A second free service in the same workspace would not: when the hours run out Render suspends the free services until the next month |
| **Render: 512 MB of memory, a tenth of a CPU** | Measured on the development machine in a container with that memory limit and no swap: the API's memory peaked at 265.2 MiB after a benchmark run and the limit was never hit. Held to a tenth of a CPU as well, it was ready 43 to 47 seconds after starting, and a request for a season's players then took about 0.1 s and a round estimate about 0.5 s. That is Docker's limit on a laptop's processor, not Render's machine |
| **Render: the filesystem is not kept** | The API writes no files, and with `STORE_COACH_REPORTS=false` it writes nothing to the database either |

## 8. Known gaps

These are not done. Decide whether they matter before sharing the address widely.

- **No authentication.** Everything the API serves is public, read-only history, so there is
  nothing to log in to, and also nothing to stop automated use.
- **No alerts for the limits.** The uptime monitor says when the API is down. Nothing tells
  you when a plan's limit is close. Look at Neon's and Render's dashboards.
- **No backup.** The database can be rebuilt from the Kaggle files with step 2.
- **The API's own documentation page**, `/docs`, is public on the API's address. The requests
  it offers to send are refused, because they carry no origin secret.
- **Not known to be in any search engine's results yet.** On 2026-12-11 the owner registered
  the site with Google Search Console, proving ownership with the file in `frontend/public/`,
  and submitted the sitemap, and reported that Search Console accepted it. Whether Google has
  listed any page since has not been checked; Search Console's "Pages" report shows that. The
  steps are under [Search engines](#search-engines).
- **Measured once on the hosts.** The first request after the API slept took 47.3 s, and awake
  the API answered a listing in about 55 ms and a round estimate in about 200 ms, from one
  client. The [results log](results.md#deployed-vercel-render-and-neon-2026-12-09) has the
  table and what it does not show. Behaviour under load was not measured on the hosts.
- **Render did not deploy on a push.** The service was created through Render's API, and the
  first push after that started no deploy; it was started through the API. Connecting the
  repository to the service in Render's dashboard should restore deploys on each commit.
