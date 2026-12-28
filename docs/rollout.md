# Regional discovery and employment checks

## Reproduce the pilot

Use Python 3.12 with the environment from the [README](../README.md). The importer requires the optional osmium package. The other commands use the base dependencies.

```sh
umask 077
python -m pip install -r requirements-bulk.txt
python -m excerpt.regions --limit 4 --total-mib 256 --file-mib 128
python -m excerpt.qualify --limit 8 --workers 2 run
python -m excerpt.qualify status
python -m excerpt.qualify teams > data/osm/team-pages.jsonl
```

[The manifest](../examples/regions.tsv) contains 50 US states, DC and 49 European country or subregion entries. Entries overlap in some countries. Change `--offset` and `--limit` to select a slice. For larger extracts check the publisher's current size first. The importer reads files serially, accounts for downloaded payloads, checks free disk space with a default 4 GiB reserve and reports each region separately. The reserve is a preflight estimate. Cache hits still need to fit the per-file limit. Failed regions keep their previous records. Review skipped and failed items before continuing. No automatic retry on a refusal or rate limit.

Sites are selected from the hosts explicitly listed in OSM. Reprocess older local PBFs once to populate the new origins table. Each check starts on the recorded host, including a www prefix if present. Candidates are interleaved across regions with technology and engineering offices ranked first. One domain is checked once per seven days by a single scheduler. Use one scheduler per directory. The local qualification database is separate from the professional database.

The checker loads robots rules, verifies the public DNS address and checks HTTPS. The office name must have distinctive words matching a title, heading, logo label or site metadata. This is a heuristic. A homepage name match alone cannot prove ownership, current employment or permission for reuse. Navigation is limited to two explicit same-host links, favoring team links over company information. Only directory qualification can follow canonical redirects, as described below. Access challenges, disallowed paths and private network addresses stop a check. Names and raw HTML are discarded after counting role labels. A site enters the review export only when an eligible page contains at least one extractable name and title. Review those URLs, terms and employer mappings before configuring the staff worker.

## Sampled results on 25 December 2026

Fourteen additional regional extracts added 4,112 distinct country and website pairs after deduplication. Including three earlier extracts, **17 regions yielded 4,494 pairs and 4,480 distinct hosts**. The first pass skipped Connecticut at 164 MiB. A second, still budgeted pass allowed 250 MiB per file and included Hawaii and North Dakota. New PBF downloads totaled 768,682,263 bytes. These are website candidates. Coverage is uneven and cannot be projected to all countries.

| Market | Country and website pairs |
|---|---:|
| Germany | 3,162 |
| United States | 866 |
| Luxembourg | 272 |
| Malta | 80 |
| United Kingdom | 68 |
| Liechtenstein | 25 |
| Monaco | 17 |
| Andorra | 4 |

In a separate 36-domain sample, 10 matched the employer name and four yielded 15 candidate roles. Six matching sites lacked extractable teams. The remaining checks included seven redirects, seven challenge markers, four HTTP 403s, three HTTP 404s, two timeouts, one certificate issue, one robots refusal and one DNS error. A page containing CAPTCHA markup is conservatively classified as a challenge and can be a false positive.

### Role-specific tests

These are selected employer sites, independent of the regional sample. Categories overlap, particularly sales management. Counts measure extracted role labels, with no guarantee that every label belongs to a unique professional.

| Publisher | Role labels | Engineers | Managers or directors | Sales |
|---|---:|---:|---:|---:|
| [Emergent Software](https://www.emergentsoftware.net/why-emergent/meet-the-team/) | 53 | 31 | 11 | 8 |
| [Buffer](https://buffer.com/about) | 47 | 27 | 11 | 0 |
| [DoiT](https://www.doit.com/meet) | 28 | 3 | 13 | 12 |
| [Gecko](https://geckoengage.com/meet-the-team) | 26 | 11 | 8 | 3 |
| [Nomio](https://nomio.com/about) | 13 | 4 | 3 | 5 |
| **Total** | **167** | **76** | **46** | **28** |

[SELECT](https://select.dev/meet) duplicated all 28 DoiT labels. It is excluded from totals. [Overjoy](https://www.overjoy.ai/about) and [Knownwell](https://knownwell.com/team/) returned 404 and 403 respectively during checks. We stopped on those responses.

```sh
excerpt --config examples/roles.toml run
excerpt --config examples/roles.toml metrics
excerpt --config examples/roles.toml export
```

The DoiT sample had 26 unambiguous links. Eight live biographies matched their roster entries, including sales, management and platform engineering. Eighteen were deferred. The pilot replayed freshly downloaded pages through the worker after parser changes, so that attempt's worker time excludes HTTP waits. DoiT's US market code represents a configured company market only. [The company lists multiple regional entities](https://help.doit.com/docs/vendor-information/general-vendor-information). This test does not locate employees or identify their precise legal employer.

### Identity resolution

The staff worker keeps employment and evidence per employer. It checks visible headings and titles, and rejects conflicting structured biography claims. Across employers a match needs both a normalized full name and a matching professional profile link explicitly declared in the named person's JSON-LD sameAs field. The biography URL, organization and title must agree. The worker hashes the normalized LinkedIn path identifier locally. It never requests that external profile. Hashes are pseudonymous and must stay private.

Four of the eight biographies had eligible references. No live cross-company person merge was established in this sample. Synthetic tests cover confirmed matches, namesakes, missing references, conflicting names, replay and suppression. Existing duplicate people with conflicting IDs are held for review. Missing evidence leaves records separate. A stale or changed profile link can still cause a missed or incorrect match. Suppression covers linked IDs and references. It cannot prevent rediscovery under entirely new identifiers.

A second check holds matching rosters of at least five distinct linked names and titles across different staff sources for seven days. The first accepted source wins and must still be checked by the operator. The check is exact and does not detect partial copies. It runs at ingestion after biography collection.

## Multilingual discovery

The qualification worker allows two page redirects in total across one company check. It accepts HTTPS on the directory domain or its exact www alias. Every host needs public DNS answers, a pinned connection, TLS verification and robots rules. A single robots redirect to the other alias at /robots.txt is allowed. Each requested path must be allowed. Loops, credentials, ports, encoded targets, query strings, fragments and external hosts are rejected. Configured biography and leadership collectors still require direct links.

Navigation and title rules cover English, German, French, Spanish, Italian, Dutch, Portuguese and Polish. They preserve published titles, recognize some role-first layouts and skip marked first-name-only fields. These are hand-written patterns with uneven coverage. Links in primary navigation and explicit team paths take priority over about pages. Common recruitment and client paths are excluded.

`python -m excerpt.qualify teams` lists recent pages with eligible biography links first, then pages with unknown link coverage, then pages with a measured zero. Within a group it orders by `details.score` and shows the components in `details.factors`. A match needs at least one name and title. The score adds 20 for the employer match, six per distinct name up to 30, 15 for a team heading, ten for a team path, ten for structured evidence and five per represented role group up to 15. It ranks pages for review. It cannot establish employment or individual lead quality. Older results sort as zero until refreshed.

### Separate pilot on 25 December 2026

The timed baseline continued on its original code. A separate database covered 29 German and 15 US domains from Berlin, Bremen, Hamburg, Connecticut and Hawaii. Of 44 checks, 17 matched the employer name. Five reached a page via a redirect and four of those matched. Three unsafe targets and one loop stopped. One [Zühlke roster](https://www.zuehlke.com/de/ueber-uns/leadership-team) scored 80/100 with six candidate roles including four management labels. The sample preceded final refinements to first-name and role-first layouts.

A second, deliberately selected set of nine German, French and Dutch rosters yielded 13 candidate labels after replay with the final parser. [Meder](https://meder-guiding.de/team/) contributed six including three engineering roles, [Welko](https://www.welko.fr/equipe/) four and [ABS GmbH](https://www.abs-gmbh.de/wir-ueber-uns/unser-team/) three. [Ubicentrex](https://www.ubicentrex.fr/equipe/) showed why a compound given name cannot stand in for a full name. [xCore](https://xcore.nl/ons-team/), [Rovecom](https://www.rovecom.nl/q-ray/over-rovecom-q-ray/team) and [Rompslomp](https://rompslomp.nl/team) yielded no eligible pairs. [BinaStar](https://www.binastar.de/unternehmen/team/) and [Jayda](https://jayda-cc.nl/team/) had challenge markers. Neither pilot ran biography verification. These results do not measure unique professionals or predict yield at scale.

### Rechecking incomplete roles

Run `excerpt --config examples/roles.toml status` for `role_queue` totals. On a successful staff refresh the worker reconciles linked roles with the latest roster, current evidence and suppressions. Older due jobs take priority within the configured biography limit. Unavailable or conflicting biography content is rescheduled after 1, 2, 4, 8 and then 14 days, subject to the source interval. Denials and identity conflicts wait at least seven days. Subsequent attempts still check robots and the current roster. The queue stores local identifiers, reasons, counts and due times. It adds no separate crawl schedule or stored page bodies.

### Rendering comparison and storage

The hosted Firecrawl HTML comparison returned the same six normalized name and title pairs as static HTML on Meder and zero on both paths for Rovecom. Two pages cannot establish the value of rendering for JavaScript-heavy sites or the behavior of a self-hosted deployment. Hosted requests can use credits. No Firecrawl account is required by the engine.

To compare private local files, save the original UTF-8 HTML and the corresponding [Firecrawl v2 scrape response](https://docs.firecrawl.dev/api-reference/endpoint/scrape) with HTML, success, status 200 and exact source URL metadata. The comparator does no networking. Use only permitted samples and remove raw files after review.

```sh
python -m excerpt.compare --static page.html --response scrape.json --url https://example.com/team --company Example
nice -n 15 python -m excerpt.storage_bench --rows 1000000
```

On this pilot machine SQLite stored one million synthetic profiles with one employment and evidence row each across 10,000 companies in 32.687 seconds (348,721,152 bytes). A thousand warm indexed lookups had a 0.0398 ms median and 0.0533 ms p95. This isolated temporary database exercise uses bulk inserts and excludes live ingestion, network, verification, ORM overhead, contacts and signals. Do not project crawler throughput from it.

## Ranked selection and sitemaps

Run `python -m excerpt.qualify --limit 10 plan` for private JSON Lines showing the next candidates and score components without HTTP requests. Use the same options with `run` to collect. The plan is a preview, so another worker or directory update can change the order. Keep one scheduler per directory.

The selector interleaves regions, keeps one job per domain and preserves the seven-day cooldown. Sector fit contributes 5, 15 or 25 points. A distinctive normalized company name matching a host label adds 25, partial matches add 12 and a non-distinctive name loses 25. Prior results must match domain, country, region and employer name. A roster within 30 days earns 15 points if link coverage is unknown, and an additional 12 if at least one biography link was eligible. A known linkless roster receives −3 instead. A large roster cannot gain extra points through volume.

After eight checked domains in a sector, recent hits contribute up to 20 points using the integer part of 50 × weighted hits / (checks + 8). A roster with zero eligible links counts as a quarter hit. Other rosters, including older records without link measurements, count as one. A country and sector with at least eight observations gets the integer average of its own score and the sector score. These weights are starting assumptions. The local ledger has only the latest check per domain. Selection priority estimates where to spend requests. The separate team page score measures candidate evidence after fetching.

If an employer homepage matches and navigation finds no roster, EXCERPT checks the host's robots declarations for a same-host HTTPS XML sitemap. It allows one map and at most one child, then one unvisited team URL. The same DNS, robots, redirect and pacing rules apply. Maps are limited to 2,000,000 bytes and 10,000 entries. The XML reader blocks DTDs, entities declared in a DTD and external resources. Compressed maps, undeclared paths, ambiguous locations and other hosts are skipped. `sitemap_reads` counts attempted map reads including failures. `sitemap_teams` counts rosters reached by that route. Direct staff sources still require reviewed URLs.

The staff checker recognizes localized profile and job labels and a small dictionary of whole-title equivalents for software engineers, software developers, project managers, sales directors and team leads. It preserves the published title. A unique linked name and matching biography are still required. Conflicting structured roles, employers and end dates block acceptance.

### Independent tests on 25 December 2026

A separate directory excluded the active benchmark queue and prior pilot hosts. The ranked sample covered 12 US, six German, two British, two Luxembourg and two Maltese domains. Eleven of 24 employer names matched. [Gensler](https://www.gensler.com/people) supplied 62 candidate labels, [Beta Systems](https://www.betasystems.com/company/management) two and [elbcloud](https://elbcloud.de/ueber-uns/) two. All three came through navigation. Five map attempts added zero rosters. Total worker time was 228.631 seconds. This sample preceded the final changes to multilingual role parsing. There was no randomized comparison with the previous selector.

In a separate test of ten selected employer rosters, [RIT Services](https://rit.services/de/team) produced six candidate roles without eligible biography links. [Synapse Executive Search](https://www.synapse-executive.com/le-cabinet/) produced five unambiguous links, including two director roles. The initial abbreviated employer label conflicted with the full publisher name. After correcting the local source configuration, replay of the freshly collected roster and five biographies through an isolated SQLite worker yielded five people with five current proof records. This is same-publisher corroboration. There was no independent employer confirmation. The bilingual dictionary was tested with synthetic pairs.

[Jobasoft](https://jobasoft.de/unternehmen/team), [jwied](https://www.jwied.de/team) and [Faktor E](https://www.faktor-e.de/agentur/team) yielded no eligible pairs. The staff checker stopped on a [newcubator](https://www.newcubator.com/team) redirect and on challenge markers at [Roland Berger](https://www.rolandberger.com/fr/locations/france/experts), [Espacité](https://www.espacite.com/notre-equipe/), [Sparring Capital](https://sparringcapital.com/equipe/) and [Convergence](https://www.agence-convergence.com/agence/lequipe). No paid API was used.

## Sitemap status

`python -m excerpt.qualify status` reports attempted map reads in `sitemap_reads` (including policy refusals), successful XML parses in `sitemap_parsed` and discovered team pages in `sitemap_teams`. `sitemap_outcomes` counts the latest stored result per domain. A logical attempt can stop before any HTTP request. Older rows contribute to legacy counters where available and appear as `legacy_unknown`. Their parse counts cannot be reconstructed.

| Outcome | Meaning |
|---|---|
| `not_reached` | An earlier check ended before the sitemap stage |
| `navigation_success` | The home page or an explicit navigation link yielded a roster |
| `no_declaration` | No eligible map declaration in robots rules |
| `no_child_map` | Index has no eligible unvisited child, including self-references |
| `no_team_url` | A valid URL set supplied no eligible team link |
| `budget_exhausted` | Another index would exceed the two-map limit |
| `invalid_xml` | Invalid or unsupported sitemap document |
| `denied` | Policy, HTTP or other collection stop at map or candidate stage |
| `transport_failure`, `parse_error` | Request failed or content processing failed |
| `empty_candidate`, `roster_found` | Candidate returned zero or at least one eligible role |

Overall status remains separate. The diagnostics do not add requests or store page contents. The first baseline predates these counters.

## 24-hour benchmark

```sh
python -m excerpt.benchmark run
# In another terminal
python -m excerpt.benchmark status
```

Run one benchmark at a time. Use a fresh `--name` for a later run. Each benchmark fixes a queue of up to 288 previously eligible hosts at startup. It schedules one qualification every five minutes and records status, latency, candidate counts and timing in a private JSON file. The default is `data/osm/benchmark.json`. Status reports median and p95 latency, hours covered, missed slots, successful team discoveries and candidate roles. This measures sustained low-power discovery. It does not measure maximum throughput, unique accepted professionals or end-to-end verification. The test makes no paid API calls. Local electricity, storage and bandwidth are excluded.

Keep the host awake, connected and signed in. A suspended machine can miss samples. A stopped process leaves partial evidence. An outdated heartbeat is reported as stale. On the pilot Linux host, the transient user service can be inspected with `systemctl --user status excerpt-qualification-24h` and stopped with `systemctl --user stop excerpt-qualification-24h`. Running the CLI directly does not create a service.

### Separate 24-hour run on 28–29 December 2026

The first run completed 288 checks across 24 hours with 59 employer matches, five rosters, 34 candidate labels, no missed slots and no paid requests. Its benchmark file has no link counts. The second run uses a frozen copy of [47ac41d](https://github.com/Abdulsaboor2004/EXCERPT/commit/47ac41dbc5b3595773322554fc704e2a73a227fc) and a separate directory. Its 288 distinct hosts exclude 715 previously reserved or checked domains. The queue contains 158 US, 66 German, 22 Luxembourg, 21 Maltese and 21 UK hosts. It runs from 28 December 14:39:03 UTC to 29 December 14:39:03 UTC. This is a different sample, so a change in counts alone cannot isolate the effect of code changes.

Read-only status on the pilot host is available with the following commands.

```sh
systemctl --user is-active excerpt-benchmark-phase7
.venv/bin/python -m excerpt.benchmark status --root data/phase7
```

The frozen run predates the selection and layout changes below. Its private qualification ledger has link counts for rosters, but its benchmark JSON omits them. Read a copy of the ledger after completion for those counts. Future runs store aggregate link counts in the benchmark file too. `teams_unknown_links` records unmeasured rosters separately. When only unmeasured rosters exist, `eligible_links` is null. In mixed runs the total covers measured rosters only.

## Selection and extraction checks on 28 December

An offline replay of the first directory changed 134 positions in a 288-host plan, with 274 hosts common to both selectors. No link counts were available in that snapshot, so this comparison measures ordering only. It does not estimate additional verified employment.

A separate live check used six German and six US sites outside the reserved sample. The selection used exact or partial brand matches before the country adjustment was added. It included six engineering and six insurance offices. Four sites matched, three of those yielded no roster and [INCYDE](https://incyde.com/about-us/) yielded two candidate labels and zero eligible biography links. On the same four extraction inputs the old and new parsers found identical pairs. No biography checks ran. The remaining eight results comprised two timeouts, two HTTP 403 responses, a challenge, an unconfirmed employer, a size limit and an I/O error. Total worker time was 101.438 seconds and API cost was zero. This small pilot preceded final defensive checks for historical and partially marked cards.

### Supported layouts

The parser accepts an explicit team member card with a unique name and role, including split text and role-first markup. A generic biography link must be the only link inside its own unambiguous card and pass the same-host URL rules. Historical or conflicting fields prevent pairing. Static parsing never executes JavaScript.

Qualification and offline comparison also read a single inline `__NEXT_DATA__` JSON script up to 256 KiB with matching `props.pageProps.company.name` and at most 200 `teamMembers`. The member fields are `name` and `jobTitle`. These field names describe one supported publisher layout. They are not a Next.js standard. Embedded-only labels are recorded in `embedded_roles` and cannot initiate biography checks or corroborate executives. A matching visible card supersedes the embedded label.

### Local renderer experiment

The [Firecrawl Playwright service](https://github.com/firecrawl/firecrawl/tree/7666c1f9ae8720a6bba271e0f60b6a217f8a5210/apps/playwright-service-ts) ran locally as a standalone component. The full Compose stack was not installed. The experiment used a loopback-only test copy, one page at a time and trusted synthetic fixtures. The browser request handler supplied fixture HTML locally after target checks and rejected all other requests. A local harness paired the known fixture URL with the successful HTML response for `excerpt.compare`. No live employer content went to a renderer.

Each pass used the same six pages five times. The table shows counts per example, independent of repeats. The nested example uses the synthetic card in [test_layouts.py](../tests/test_layouts.py). The two dynamic cases inserted that card synchronously into an empty main element. One included the matching embedded roster before insertion.

| Fixture | Static labels | Rendered labels | Static eligible links | Rendered eligible links |
|---|---:|---:|---:|---:|
| Simple heading and role | 1 | 1 | 0 | 0 |
| Nested card | 1 | 1 | 1 | 1 |
| Embedded roster with dynamic card | 1 | 1 | 0 | 1 |
| JavaScript-only card | 0 | 1 | 0 | 1 |
| Conflicting names | 0 | 0 | 0 | 0 |
| Empty page | 0 | 0 | 0 | 0 |

Across two 30-request passes the static extraction medians were 0.509 and 0.538 ms. Local request, rendering and extraction medians were 79.17 and 97.73 ms. The second pass had a 121.1 ms p95 and a sampled peak of 537 MiB summed RSS for the service and its descendants. Shared memory can be counted multiple times. These timings exclude browser startup and publisher network latency. They describe fixture processing on one host. Neither confirmed employment nor real-world incremental yield was measured. The local service was stopped after the test.

The offline comparator reports `overlap_links`, `static_only_links` and `firecrawl_only_links` for normalized name, title and exact biography URL tuples. A changed URL can move a tuple between sets without adding a person. Keep rendering opt-in and require independent biography evidence before counting employment.

## Optional services

[Self-hosted Firecrawl](https://docs.firecrawl.dev/contributing/self-host) would add a Docker Compose stack and browser rendering. Test that separately if a reviewed sample shows that otherwise accessible sites require JavaScript. It is unnecessary for the measured static rosters. [DataForSEO Business Listings](https://dataforseo.com/pricing/business-data/business-listings-api) and [Google Organic](https://dataforseo.com/pricing/google-serp/google-organic-serp-api) are paid discovery options. Evaluate incremental cost per new accepted employer or professional against the free baseline before adopting them. The automated pipeline uses neither service. The manual Firecrawl comparison above was separate.

## Attribution

© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). [Geofabrik GmbH](https://download.geofabrik.de/) provides the [regional catalog](https://download.geofabrik.de/index-v1.json) and PBF extracts. The manifest selects, reorders and labels regions. Imports filter office tags, normalize website hosts and group by country under the source database's [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The private qualification table retains the map object URL, country, employer name, recorded host and discovered team URL for publisher attribution. The linked employers retain rights to their materials. See [credits](../CREDITS.md).
