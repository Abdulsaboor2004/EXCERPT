# Employment discovery checks · 28 December 2026

Results below come from separate samples outside the running 24-hour benchmark. All network checks used the existing HTTPS, host validation, publisher policy and pacing rules. Stops remained in the denominator. Paid API spend was zero. No accepted professionals were produced by these checks.

## Biography discovery

EXCERPT reads the visible anchor, its accessible name, an unambiguous `aria-labelledby` name with an optional action label and portrait alternative text. Generic links such as “Read bio” need a unique name, role and destination inside the same card. The matcher inspects at most five ancestors. It skips conflicting identities, multiple generic destinations, off-host URLs and embedded-only labels. A subsequent biography must still agree with the roster. Link eligibility alone cannot establish employment.

A targeted pilot used company leadership pages separately from directory qualification. The first two batches attempted 12 unreserved sites. [InsightFinder](https://insightfinder.com/company/team/), [Forfusion](https://www.forfusion.com/team), [Causeway](https://www.causeway.com/team), [ToolsGroup](https://www.toolsgroup.com/leadership-team/), [Unanet](https://unanet.com/about/leadership) and [Cerby](https://www.cerby.com/about-us/leadership) yielded 59 labels in total. Both link matchers returned zero eligible links on that input. Four other sites returned HTTP 403 and two showed challenge markers. Unanet exposed 11 “Read bio” actions. That observation prompted a new rule for explicit biography actions, including nested controls.

A separate four-site check after that change yielded zero labels at [Tealium](https://tealium.com/company/leadership/), 16 at [Improving](https://www.improving.com/company/leadership/) and two HTTP 403 responses. On the same Improving page and candidate labels, the matcher from 505e3cc found 15 possible destinations while the experimental matcher returned zero. We corrected synthetic failures involving decorated links and mixed name, title and action text. The specific cause on Improving remains unconfirmed. No raw HTML was retained and no publisher was immediately rechecked. Neither the recovered count on Improving nor the eligible count after the Unanet change is known. No live biography verification ran in these batches.

### Inline biographies and link regression checks

An employer can publish a biography in a disclosure, dialog or popover inside the roster. EXCERPT checks the local control, name, title and a paragraph of narrative. A linked panel must repeat its card’s name and role. Generic disclosure actions require a direct parent card. The parser drops the narrative. It makes no extra request for these controls.

`inline_bios` counts roster labels with this evidence. A label can also have a separate biography URL, so adding the inline and linked counts can double count people. Only a separate page with agreeing evidence can corroborate an employment through the staff driver. Normal identity, suppression and ingestion checks still apply.

Qualification and offline comparisons return `link_reasons` with one outcome per label. The counts cover eligible links, embedded-only labels, conflicting roles, executive routing, invalid destinations, unattributed links, multiple destinations and shared destinations. If any roster predates these measurements, its missing metric remains unknown in the combined loss report. No names or destination URLs appear in these counts.

On 31 December 2026 we ran the same synthetic cards through three matchers. The 11 positive cases include profile actions, contact links beside a biography, two-part accessible names and equivalent relative and absolute URLs. The 14 negative cases include ambiguous identities, unsafe links and navigation. Six earlier working layouts served as controls.

| Matcher | New positive cases recovered | Negative cases incorrectly linked | Earlier working layouts retained |
|---|---:|---:|---:|
| `505e3cc` | 0/11 | 1/14 | 2/6 |
| `cdfe9e8` | 0/11 | 2/14 | 6/6 |
| Revised | 11/11 | 0/14 | 6/6 |

These are targeted regression cases. They cannot estimate real-world precision or recall. Separately, the comparison and replay paths now normalize the employer domain on `www` pages while still requiring the exact source host for each destination. This fixed a reproducible synthetic failure. We did not revisit Improving or Unanet during cooldown. Their live results remain unknown.

Run `.venv/bin/python -m pytest -q tests/test_biographies.py tests/test_layouts.py tests/test_losses.py` for the offline checks.

## Three-directory comparison

Three reviewed software-related domains per source were selected in the Berlin metro area. The planning pool excluded 80 hosts occurring in at least two of the three input snapshots across their full extents. ROR coordinates can be city centroids. ROR and OSM cover larger areas than the single Overture shard. This small, intentionally selected sample cannot establish a winning source.

| Source | Checks | Matched | Roster | Eligible links | Qualification seconds |
|---|---:|---:|---:|---:|---:|
| ROR | 3 | 0 | 0 | 0 | 6.430 |
| Overture | 3 | 1 | 0 | 0 | 16.979 |
| OSM via Geofabrik | 3 | 1 | 0 | 0 | 16.922 |

With identical per-domain limits, nine attempts used 17 HTTP requests and 40.331 worker-seconds. Five access stops, one technical failure, one unconfirmed domain and two matches without rosters accounted for every check. No paired staff sample existed.

### Reproduce with fresh, private working directories

Use reviewed labels as in the [sampling guide](source-review.md#matched-offline-plans). Keep previous reservations and cooldowns out of the new sample. Never point collection at an active directory. Use a separate copy of each snapshot.

```sh
python -m excerpt.coverage --snapshots data/test/ror data/test/overture \
  --osm data/test/osm --reviewed data/test/reviewed.jsonl \
  --seed berlin-08 --per-group 3 --plan data/test/plan.jsonl
python -m excerpt.losses collect --campaign berlin-08 --plan data/test/plan.jsonl \
  --ror data/test/ror --overture data/test/overture --osm data/test/osm \
  --journal data/test/results.jsonl
python -m excerpt.losses report --campaign berlin-08 --plan data/test/plan.jsonl \
  --journal data/test/results.jsonl
```

Only `collect` makes website requests. Omit both `--osm` options for a two-source comparison. Planning interleaves the sources within each metro and sector. The collector checks country balance and source membership and rejects shared hosts. Each invocation allows at most 100 reviewed hosts. Reported links per attempt include all attempted domains. If a roster lacks a link measurement the rate is unavailable. For [staff trials](trials.md) the country, biography budget and cadence must also balance. Use a new campaign label after changing collection or matching rules.

## Selective JavaScript replay

The optional Linux command compares one previously permitted, saved HTML page with its locally rendered copy. It skips pages with usable static biography links, unsupported content, login or challenge markers, pages without executable inline scripts and pages without team or company cues. Supply the exact approved URL and a trusted runtime. Review access and reuse terms before keeping an HTML file. Delete it after evaluation.

The pilot used Playwright 1.58.1 and its matching Chromium headless shell. The machine already had Node.js, Bubblewrap, a systemd user session and namespace support. A dedicated directory with only the trusted runtime is sufficient. Example setup for a new host follows.

```sh
runtime="$PWD/data/replay-runtime"
mkdir -p "$runtime"
npm install --prefix "$runtime" --ignore-scripts playwright@1.58.1
PLAYWRIGHT_BROWSERS_PATH="$runtime/browsers" node "$runtime/node_modules/playwright/cli.js" install chromium --only-shell
python -m excerpt.render --runtime "$runtime" --static data/approved.html \
  --url https://example.org/team --company Example
```

The runtime has a separate network namespace, read-only dependencies, temporary browser storage, a 768 MiB service limit, a one-core CPU quota and a 12-second service deadline. The browser receives only the supplied document. Service workers and further requests are blocked. External scripts and remote APIs therefore cannot hydrate an empty page. The command fails if isolation cannot start. It returns aggregate counts and never inserts rendered labels into the staff ledger.

[Plausible](https://plausible.io/about), [Automattic](https://automattic.com/about/) and [Airbyte](https://airbyte.com/company/about-us) supplied three public company pages. Static extraction found four labels in total, all from Airbyte, and zero eligible links. Offline rendering added zero labels and zero links. Cold comparisons took 1.836, 2.268 and 1.897 seconds respectively, including startup. An inline synthetic card added one link. Keep browser replay out of normal collection until a larger sample shows an improvement.

## Dutch and Polish evaluation

This service uses the [ESCO classification of the European Commission](https://esco.ec.europa.eu/). The [five additional occupation identifiers](../excerpt/accuracy.py) are distinct from the original benchmark. The new preferred labels became development data once they informed rule changes. The 57 alternate labels were evaluated after those changes. No rules were tuned against their outcomes.

```sh
python -m excerpt.accuracy --root data/esco --independent --fetch
python -m excerpt.accuracy --root data/esco --independent --alternatives
```

| Sample | Correct matches | False matches against four other occupations |
|---|---:|---:|
| Preferred before changes | 0 / 10 | 0 / 40 |
| Preferred after changes | 9 / 10 | 0 / 40 |
| Held-out alternatives | 2 / 57 | 0 / 228 |

The original reference filter rejected eight preferred comparisons, and the localized title filter rejected two. After tuning, five Dutch and four Polish preferred labels matched. One Polish data-management label remained too broad. Both alternate matches were Dutch. Among 55 misses, 44 localized labels were unsupported and 11 had no whole-title equivalence. Separate synthetic changes to seniority, unit, geography and history produced zero matches in 268 checks, including labels already rejected in their base form. These checks do not establish production precision. The original benchmark remained at 20/35 preferred and 21/185 alternate matches.

## Adaptive staff scheduling

To enable the experimental policy for ordinary `run` or `watch`, set `adaptive_staff = true` at the top of the TOML file before any source tables. Use [observational trial tags](trials.md#run-a-paired-trial) for the reviewed staff publishers. Matched trial commands force fixed scheduling. The default scheduler is unchanged.

The scheduler examines the first 64 due jobs. Only free, tagged staff jobs sharing the front job’s campaign, cadence and biography budget can exchange places. The 30-day history must match publisher ID, domain, source, sector and region. Start a fresh campaign whenever the source configuration changes. A source needs two completed runs and no interrupted or paid history in that window to earn a score. The numerator counts distinct canonical people still present in completed trial records. The denominator adds 30 seconds to recorded worker time, including failed attempts. This smoothing is a starting assumption. The score measures recent coverage per worker time. A recurring person can still contribute to multiple publishers.

When the recent campaign launch count modulo four is three, the oldest due job retains priority. This gives less-tested jobs a turn. Concurrent workers may observe the same campaign count. Expired leases and previously successful jobs overdue by a full interval retain their positions. Claims still enforce due times, dependency ordering and row locks. No new network requests, shorter cooldowns or changes to verification standards follow from a score. Deployment performance remains unmeasured.

## Berlin technology comparison and biography checks on 31 December 2026 UTC

The larger directory trial and the targeted biography checks answered different questions. Both used the parser from `5fe06e7`, local CPU, no paid APIs and no browser rendering. The two sites identified on 28 December, Improving and Unanet, remained inside the seven-day cooldown. Neither was fetched again.

### Directory trial

We selected 12 new technology businesses from each of the three existing Berlin-area samples, up from three per source in the 28 December published comparison. We used the existing ROR and Overture coordinates and the Geofabrik Berlin region. The sample includes hardware and software companies. It measures this particular selection of sites, not the overall quality of any directory. A directory location does not confirm an office or headquarters.

Before selection we excluded prior reservations and checked domains. The planner excluded 80 shared hosts across the three snapshots. The private plan used the seed `berlin-tech-10`, interleaved the sources and applied the same navigation limits to all 36 hosts. Each attempt used a writable snapshot copy. No active collector or production database participated.

| Source | Attempts | DNS failures | No HTTP request | Attempted GETs | Other stop | Worker seconds |
|---|---:|---:|---:|---:|---|---:|
| ROR | 12 | 11 | 11 | 2 | 1 challenge marker | 31.241 |
| Overture Places | 12 | 11 | 11 | 1 | 1 HTTP 403 | 7.166 |
| © OpenStreetMap contributors via Geofabrik | 12 | 11 | 10 | 3 | 1 challenge marker | 16.147 |
| Total | 36 | 33 | 32 | 6 | 3 stops | 54.554 |

DNS failures and attempts with no HTTP request overlap. One lookup failed after a GET. A challenge marker can appear in ordinary HTML. We stopped on both markers. The environment could resolve some hosts, but these observations cannot distinguish a bad directory record from a local resolver or network limitation.

All 36 attempts ended before a qualification decision. No employer match, roster, staff trial or accepted professional resulted. There is no evidence here for ranking the directories. The original run counted GET attempts at the transport boundary. We checked the source, status, elapsed time and order against the private journal, then reclassified the recorded outcomes offline. That replay sent no requests.

### Direct team and company pages

A separate diagnostic used 13 fresh company sites. Its 22 GET attempts included robots policies. Eight pages passed the access and employer checks. We compared `505e3cc`, `cdfe9e8` and `5fe06e7` on the **same HTML and same candidate labels** in memory. This isolates link attribution from name extraction. Only aggregate counts were retained.

| Readable source | Candidate labels | No attributed link | Invalid destination | Executive route |
|---|---:|---:|---:|---:|
| [GitLab](https://about.gitlab.com/company/team/e-group/) | 9 | 8 | 0 | 1 |
| [Cal.com](https://cal.com/about) | 18 | 8 | 9 | 1 |
| [Fly.io](https://fly.io/about/) | 7 | 6 | 0 | 1 |
| [Sentry](https://sentry.io/about/), [Supabase](https://supabase.com/company), [Vercel](https://vercel.com/about), [Shopify](https://www.shopify.com/about) and [DigitalOcean](https://www.digitalocean.com/about) | 0 | 0 | 0 | 0 |
| Total | 34 | 22 | 9 | 3 |

[Grafana](https://grafana.com/about/team/) returned a 308 redirect. [Cloudflare](https://www.cloudflare.com/people/) triggered the challenge detector. [ClickHouse](https://clickhouse.com/company/our-team) had a transport error, [Cisco](https://newsroom.cisco.com/c/r/newsroom/en/us/executives.html) a DNS failure and [Oracle](https://www.oracle.com/corporate/executives/) an HTTP 403. We did not retry these stops.

All three matchers found zero eligible biography URLs. The new parser found zero qualifying inline biographies. No linked biography was requested, no employment was corroborated and no professional was accepted. There was no measurable gain or loss in this sample. Without a reviewed set of known valid links, these counts cannot estimate recall. Seven Fly.io labels had an anchor nearby, which alone does not establish its ownership or purpose.

The next useful experiment is a small, permission-reviewed set of pages known to publish same-host staff profiles. Test the resolver on a fresh control before reserving a larger directory cohort. Keep diagnostic sites separate from the directory comparison.

## Berlin IT trial and profile controls

On 31 December 2026 UTC we checked two separate groups. One tested whether EXCERPT could discover profiles at 100 commercial IT sites. The other tested a known staff directory outside the business sample. No paid APIs, browser rendering or CRM writes were used.

### Resolver diagnosis

The system resolver was active. GitHub, www.python.org and example.org resolved to public addresses. A DNS-only recheck of the 33 earlier failures returned a public answer for five recorded hostnames and seven variants with the www prefix added or removed. The sets can overlap. No website request followed those lookups. The result does not establish that the remaining domains are invalid or that a particular DNS provider is responsible.

Before the trial, 15 of 50 recorded hostnames in each group resolved. We kept all 100 in the plan. Of 70 preflight misses, 15 did not end in DNS failure during collection. Five of the 30 preflight successes later had a DNS failure. A redirect can require another lookup. The observations support measuring availability per attempt rather than discarding an employer after one lookup.

The resolver now retries only a temporary `EAI_AGAIN` error once, after one second. It validates every returned address before connecting. No alternate resolver or host substitution was used. The journal distinguishes temporary, no-address, other and legacy unknown errors. All 60 terminal DNS failures in this trial were no-address responses. The retry cannot correct those.

### Matched commercial sample

We chose 50 fresh IT businesses apiece from Overture Places and © OpenStreetMap contributors via Geofabrik. Both had sufficient Berlin IT listings for equal groups. ROR did not enter the comparison. We excluded earlier reservations, previously checked domains, duplicates and cross-directory overlaps. The two compared snapshots shared 24 hosts. Directory membership indicates a regional listing, not necessarily headquarters. This is a selected sample.

We interleaved the sources with seed `it-berlin-11` and ran at most three distinct domains at once. The same host, HTTPS, robots, navigation, cooldown and page limits applied in both groups. Every job wrote a journal entry. We replayed the journal offline and checked that the report matched the collection output.

| Measure | Overture | OpenStreetMap | Total |
|---|---:|---:|---:|
| Domains attempted | 50 | 50 | 100 |
| DNS failures | 30 | 30 | 60 |
| Attempts without a GET | 30 | 29 | 59 |
| HTTPS GET attempts | 54 | 40 | 94 |
| Access stops | 6 | 7 | 13 |
| Other technical failures excluding DNS | 1 | 8 | 9 |
| Completed qualification decisions | 13 | 5 | 18 |
| Employer matches | 11 | 5 | 16 |
| Rosters | 6 | 0 | 6 |
| Candidate labels | 57 | 0 | 57 |
| Qualifying inline biographies | 0 | 0 | 0 |
| Eligible biography links | 0 | 0 | 0 |
| Worker seconds | 147.115 | 86.090 | 233.205 |

One DNS failure followed a GET. The 13 access stops comprised five challenge markers, six rejected destinations and two HTTP 403 responses. The nine remaining technical failures comprised six operating system errors, two 404 responses and one timeout. Of the 18 decisions, six found a roster, nine matched without a roster and three could not confirm the employer. One more site matched before a later stop. Worker seconds sum per-site time, so they differ from wall time.

Of 57 labels, 35 had invalid destinations, 16 lacked an attributable link and six followed the separate executive route. One roster contributed 34 invalid destinations. No linked biography qualified for a request. There were no staff attempts, corroborated employments or accepted people from this sample. Overture supplied more roster labels here. These results do not establish superior employment verification yield.

### Separate profile controls

The [Electronic Frontier Foundation staff directory](https://www.eff.org/about/staff) provided a layout control only. It is a nonprofit and was excluded from commercial results. The [Open Source Initiative team page](https://opensource.org/about/team) encountered a transport error and the [Linux Foundation leadership page](https://www.linuxfoundation.org/about/leadership) encountered a DNS failure. These checks used five GET attempts in total, including robots and the two linked biographies.

The baseline `5530f0f` and revised matcher both found 13 labels and 12 eligible links on the EFF page. One shared destination remained excluded. Both sampled biography pages repeated the name in two page titles and a single profile article. The old verifier required exactly one page heading and matched neither. The updated verifier matched both titles on the same in-memory responses. It requires a marked article with a single header name, agreeing decorative page titles, one explicit role field and the existing title and status checks. It rejects conflicting names and historical roles. These two examples guided development and do not estimate independent accuracy. No people or profiles were stored.

The visible-card parser now recognizes an adjacent name, role and person-specific paragraph without a separate disclosure control. It discards the prose and never treats it as a second source. Synthetic tests cover this pattern. There was no measured live gain in inline counts. The next test needs independently reviewed commercial staff pages with confirmed same-host biography links and a separate set of visible biography cards.
