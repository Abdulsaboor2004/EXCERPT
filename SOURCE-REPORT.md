# EXCERPT source results

Pilot snapshot from 25 December 2026 UTC. The [credits and licenses](CREDITS.md) identify publishers, software and research. All counts below refer to this run or the identified catalog snapshot. There are no individual profiles in this report.

## Which sources delivered data?

| Source | Contribution | How to interpret it |
|---|---|---|
| [Wikidata Query Service](https://query.wikidata.org/) and [CEO statements](https://www.wikidata.org/wiki/Property:P169) | 545 sector companies, 99 raw claims, 94 eligible role pairs for 93 people | The identity and employer starting point for all 68 confirmed people. A missing end date alone cannot confirm employment. |
| [CNCF Cloud Native Landscape](https://github.com/cncf/landscape/blob/master/landscape.yml) | 1,672 catalog domains, 38 of the 123 matched companies | 18 confirmed people were at catalog-matched employers. The other 50 were at companies matched through the [supplementary domains](examples/discovery.toml). These are matching paths, not additional people. |
| Employer pages reviewed manually | 83 decisions against 80 distinct URLs, with 66 approvals and 17 rejections | Earlier review evidence includes leadership rosters, individual biographies and announcements. |
| Employer pages processed automatically | 100 name–role pairs from 13 of 18 configured sites | 12 corroborated CEO roles, 87 employer-only claims and 1 conflicting claim. Ten of the 12 corroborations were already approved. Two filled earlier gaps. |

The 94 candidate pairs ended with 68 confirmed, 17 conflicting and 9 pending. The 68 confirmed individuals have 68 employers. No email or phone verification was measured. All contributions overlap. Do not add people, domain matches and roster counts.

## Employer ranking

Rank measures extracted role pairs per configured employer. Ties share rank. Incremental confirmations compare the 68-person export with the earlier 66-person export. One run cannot establish accuracy, repeatability or cost per person at scale.

| Rank | Employer page | Extracted roles | CEO check | New people confirmed |
|---:|---|---:|---|---:|
| 1 | [Databricks](https://www.databricks.com/company/leadership-team) | 14 | Matched | 0 |
| 2 | [Harness](https://www.harness.io/company/about-us) | 12 | Matched | 0 |
| 3 | [Pinecone](https://www.pinecone.io/company/) | 10 | Matched | 0 |
| 4 | [Netlify](https://www.netlify.com/about/) | 8 | Matched | 0 |
| 4 | [SUSE](https://www.suse.com/leadership/) | 8 | Matched | 0 |
| 4 | [UiPath](https://www.uipath.com/about-us/leadership/) | 8 | Matched | 0 |
| 7 | [Elastic](https://www.elastic.co/about/leadership/) | 7 | Contradicted the candidate | 0 |
| 7 | [FreeAgent](https://www.freeagent.com/company/) | 7 | Matched | 0 |
| 7 | [IONOS](https://www.ionos.com/management) | 7 | Matched | 0 |
| 7 | [Nemetschek](https://www.nemetschek.com/en/company/about-us) | 7 | Matched | 1 |
| 11 | [Lokalise](https://lokalise.com/about/) | 6 | Matched | 0 |
| 12 | [Mapbox](https://www.mapbox.com/company/leadership) | 5 | Matched | 0 |
| 13 | [Qt Group](https://www.qt.io/investors/governance/management/) | 1 | Matched | 1 |
| 14 | [Amplemarket](https://www.amplemarket.com/about) | 0 | No qualifying cards | 0 |
| 14 | [Bechtle](https://www.bechtle.com/de-en/about-bechtle/company/management) | 0 | No qualifying cards | 0 |
| 14 | [Tailscale](https://tailscale.com/company) | 0 | No qualifying cards | 0 |
| 14 | [Cloudinary](https://cloudinary.com/) | 0 | CAPTCHA marker | 0 |
| 14 | [Second Front Systems](https://www.secondfront.com/) | 0 | HTTP 403 | 0 |

A zero is a result for the automated collector. Some of these employers supplied evidence during earlier manual review. A CAPTCHA keyword can occur in an ordinary form. An HTTP refusal can occur at the robots check or the page itself. Neither establishes that a login would fix the issue.

The earlier exploratory sample of 30 pages returned 14 usable HTML responses, 7 HTTP 403s, 7 CAPTCHA markers and 2 HTTP 404s. The final 18-site run reused the 14 accessible pages and added four homepage seeds. The samples overlap and the latter is deliberately biased toward accessible sources. Neither is a web-wide success rate.

## OSINT Framework coverage

[Justin Nordine and contributors](https://github.com/lockfale/OSINT-Framework) maintain the [directory and legend](https://osintframework.com/). The [public catalog](https://osintframework.com/arf.json) matched [revision 08720d5](https://github.com/lockfale/OSINT-Framework/blob/08720d5b594cb7513d7ec81f8e70c400375a85fc/public/arf.json) byte for byte. The Git blob was `d6192ec713e4ac1145f5f5f3aae7130e8e55c145`.

We screened metadata for 1,171 entries across 33 categories, representing 1,111 distinct URL strings. We did not individually test 1,171 services. No Framework-listed tool directly delivered pilot profiles. No catalog URL or normalized hostname matched the retained service endpoints or employer evidence and start URLs. Host comparison lowercased names and removed a leading www. It cannot identify indirect upstream dependencies. The Framework was a research reference.

| Mutually exclusive catalog group | Entries |
|---|---:|
| Live, free, no registration, invitation or deprecation | 650 |
| Same filters with freemium or free/freemium pricing | 133 |
| Registration flag set | 211 |
| Missing registration metadata | 99 |
| Remaining entries failing another filter | 78 |
| Total | 1,171 |

The 650 shortlisted entries represent 626 unique URL strings. Of these entries, 147 advertise an API. In Business Records, 16 of 32 entries qualified and 5 of the 16 advertise an API. These flags do not verify anonymous API access, uptime, redistribution rights or B2B relevance. Government registers remain outside the pilot.

### Fit for a free, unattended pipeline

The ordering is a practical triage judgment. The official tags describe access mechanics, not quality. EXCERPT uses U as shorthand for all four flags explicitly false. The 99 incomplete entries stay separate. Tags overlap.

| Priority | Meaning | All entries | In free shortlist | Reason |
|---:|---|---:|---:|---|
| 1 | U, untagged, local shorthand | 519 | 362 | Check for reusable structured bulk feeds and public APIs first. |
| 2 | T, local installation | 254 | 191 | Reproducible processing can scale. Installation alone supplies no data. |
| 3 | M, manually edited URL | 134 | 95 | Useful for narrow lookups where supported, usually dependent on known inputs. |
| 4 | D, Google search query | 46 | 33 | Use for finding primary sources. Results can vary and duplicate records. |
| 5 | R, registration required | 211 | 0 | Outside the current no-signup constraint. |

For a non-overlapping breakdown of the free shortlist, count 362 untagged, 184 T-only, 68 M-only, 6 D-only and 30 multi-tag entries. No R entries pass that filter.

### Reproduction

1. Traverse the pinned catalog recursively and count only nodes without a children field. Inspect `localInstall`, `editUrl`, `googleDork` and `registration` as booleans. Require `status == "live"` and literal false for `registration`, `invitationOnly` and `deprecated` before filtering pricing. Count URL strings without merging repeated category entries.
2. Group the private `team.jsonl` by domain and status. Left join all configured domains in `leadership.json` to keep failures. Compare the resulting counts with `summary.json`. The [collector](excerpt/leadership.py) only corroborates eligible CEO roles.
3. Compare confirmed IDs with earlier approvals in the private `reviews.jsonl` and inspect the evidence URLs in `candidates.jsonl`. Prior approvals may expire. Recalculate after a refresh and date new results separately.
