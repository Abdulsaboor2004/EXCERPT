# Design and limits

## Boundary

EXCERPT produces private structured data for a separate application. A professional is the unit of identity. Companies, country offices, jobs, contacts and signals are related records. A person can have multiple open roles and no usable work contact. Use the active-role export as a starting point for a CRM projection. Historical people without an active role remain in storage.

The CLI manages collection. The CRM owns its user interface, integrations, recommendations, outreach, identity collection, billing and customer permissions. Future bridges can map the stable IDs to external objects. Do not put independent customers' visit histories in the same database.

## Operating model

1. Schedule approved feeds by source. Process profile partitions before dependent inputs. Use a durable job record for each feed.
2. Validate each record and match canonical IDs. Reject unknown sectors and countries outside the configured scope. Defaults cover US, Canada, UK, Europe, UAE, Australia and New Zealand. Use the two-letter country code GB for the UK. To include selected PK or IN business IDs without broadly targeting either country, set the top-level `incidental_companies` list.
3. Commit data and the cursor together. A crashed worker loses its lease after five minutes. A replacement starts at the committed cursor for unchanged input. A changed file restarts from the beginning. Evidence, contacts and signal IDs make replays safe.
4. Queue missing business channels. Scan configured supplements when needs are due. Normalize values and keep verification separate. The queue is local to the database. It does not buy enrichment credits.
5. Index incoming company signals and recognized individual events separately. Calculate scores on demand. A company signal reflects an account-level event. It does not establish that a specific employee expressed interest.
6. Run with process supervision. Source errors back off from one minute, with long deferral on denied access. Inspect job age, last error, skipped rows and queue depth. If a source is withdrawn, remove it from the configuration and restart all workers.

PostgreSQL workers use [row locking with SKIP LOCKED](https://www.postgresql.org/docs/current/sql-select.html) and transaction-level locks for conflicting people and companies. A job is a source partition. Adding processes to a single source will not speed up that partition. The serial demo requires no separate message broker or distributed compute runtime.

## Design evidence

[Apollo's job-change enrichment](https://knowledge.apollo.io/hc/en-us/articles/5130064363661-Enrich-Contacts-with-Job-Changes) uses ordered providers and exposes credit costs. [Clay's conditional runs](https://university.clay.com/lessons/ai-formulas-conditional-runs-automated-outbound) avoid work when an earlier step already produced a result. [ZoomInfo's public description of signals](https://finance.yahoo.com/news/zoominfo-copilot-winter-release-delivers-141500492.html) illustrates the use of engagement signals. These are documented product behaviors. They do not establish each vendor's private infrastructure.

[Email validation](https://github.com/JoshData/python-email-validator) and [phone validation](https://github.com/google/libphonenumber/blob/master/FAQ.md) cannot establish that a particular person is reachable. Measure bounces through authorized delivery feedback independently. No outreach occurs in this release.

## Limits before production

- This is an operator pilot. There is no measured coverage or throughput guarantee for a large population. Benchmark the whole import, refresh and deletion cycle on representative independent sources.
- Processing is row-oriented. A large deployment will need bulk staging, set-based merges, partitioned event retention, database migrations and a separate indexed search projection. The current export performs multiple reads per person.
- The scheduler retries whole feeds. Unmatched events require a later replay. Supply multiple enrichment providers as a consolidated ordered feed for predictable results on distributed workers. A general provider cost controller and per-record scheduling across remote services are future work.
- Source matching requires canonical IDs. Employment is keyed by person, employer and start date. Two simultaneous roles at the same company on the same start date cannot yet be separated. An organization transfer may represent a second job. Review job-change signals before use.
- Verification results and event identities are trusted imports. No independent mailbox verification, deanonymization, browser automation, live PostHog bridge, arbitrary natural-language agent or machine-learning model is bundled.
- The service does not determine legal rights or obligations for operators. Public professional data may still be personal data. Review the intended processing, applicable notices, retention, exports and deletion obligations before collecting at scale. See [UK ICO guidance](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing/) and [California's data broker guidance](https://privacy.ca.gov/drop-for-data-brokers/account-creation-fees-and-annual-registration/).
