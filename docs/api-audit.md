# API source evaluation

25 December 2026 UTC · 147 directory rows · 143 distinct URLs

Credits to Justin Nordine and [OSINT Framework contributors](https://github.com/lockfale/OSINT-Framework/blob/08720d5b594cb7513d7ec81f8e70c400375a85fc/public/arf.json). Row numbers follow depth-first catalog order after applying the [free shortlist filter](../SOURCE-REPORT.md#reproduction) and requiring api to be true. Repeated rows stay visible. A catalog flag does not prove anonymous API access, a license or B2B coverage.

**Adopt** 2 · **Exclude** 126 · **Hold** 14 · **Utility** 5

Anonymous tests were limited to two regional OSM file headers (Liechtenstein and Luxembourg), Overpass status, Common Crawl collection metadata and Internet Archive availability for example.com. LittleSis blocked the documentation reader. Other results are documentation checks, installation flags or unknown. An unknown means access remains unverified. No arbitrary tools were installed, no credentials were used, and no irrelevant endpoint was probed. A hold means no connector. Independent products sourced from the same directory do not imply permission for downstream marketing.

91 rows still have unknown access. A further 30 have only an installation flag. Neither group is approved for anonymous ingestion.

The two adopted entries point to one upstream dataset. Use [OpenStreetMap contributors’ data](https://www.openstreetmap.org/copyright) via [Geofabrik](https://download.geofabrik.de/) for company candidates only. No entry was approved as a bulk feed of verified professionals.

## Follow-up pilot

The three anonymous file downloads produced 395 distinct country and domain pairs. Filtering noncommercial indicators and conflicting country tags reduced the replay to **382 candidate websites**. Luxembourg contributed 272, Washington DC 85 and Liechtenstein 25. The raw download and first import took about 92 seconds in total. A separate 100,000-row synthetic SQLite insertion test took 0.88 seconds, excluding downloads and PBF decoding. It measures local storage only.

The following employer URLs came from separate employer research. None came from the OSM sample. During a single scheduled pass on 25 December 2026 the worker spent 67.21 seconds in total and used no paid APIs.

| Employer | Eligible links | Checked | Matched | Shared contacts | Worker seconds |
|---|---:|---:|---:|---:|---:|
| [ADP](https://www.adp.com/about-adp/leadership) | 14 | 8 | 8 | 1 phone | 25.16 |
| [Red Hat](https://www.redhat.com/en/about/company/leadership) | 7 | 7 | 7 | 1 email | 22.51 |
| [Nemetschek](https://www.nemetschek.com/en/company/about-us) | 6 | 6 | 3 | 0 | 19.54 |

Three biographies failed the agreement check. Six ADP links were beyond the first budget. These are mainly senior leaders. Matching two pages from one employer cannot measure real-world accuracy or predict the yield for other employers. Sales and engineering individual contributors were tested with synthetic layouts.

## Catalog decisions

| # | Directory entry | Access evidence | Action | Assessment |
|---:|---|---|---|---|
| 1 | Sylva Identity Discovery (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 2 | NameCheckup | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 3 | Github User (M) | Unknown | Exclude | Public activity cannot establish current employment. No account lookups. |
| 4 | Keybase | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 5 | MIT PGP Key Server | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 6 | ProtonMail users (M) | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 7 | ProtonMail Domains (M) | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 8 | Reacher Github (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 9 | Email Reputation | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 10 | ViewDNS.info | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 11 | IP2WHOIS | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 12 | Recon-ng (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 13 | Google's Certificate Transparency | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 14 | crt.sh - Certificate Search | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 15 | CertKit - Certificate Transparency Log Search | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 16 | Mnemonic | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 17 | URL Void | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 18 | ThreatMiner.org | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 19 | Webroot BrightCloud URL/IP Lookup | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 20 | Shadowserver Foundation | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 21 | Cisco Umbrella Popularity List | Unknown | Hold | Domain popularity alone is insufficient to identify a business or staff. |
| 22 | Change Detection | Operator key | Utility | Website change monitoring for operator-managed instances only. [Source](https://changedetection.io/docs/api_v1/) |
| 23 | Sn1per (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 24 | Belati (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 25 | EyeWitness (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 26 | Hunting-New-Registered-Domains (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 27 | Windows Defender Security Intelligence (WDSI) | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 28 | Google Safe Browsing | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 29 | ROADtools (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 30 | Stormspotter (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 31 | Cloud Custodian (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 32 | SpiderFoot (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 33 | theHarvester (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 34 | Team Cymru IP to ASN | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 35 | IP to ASN DB | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 36 | PeeringDB | Use restricted | Exclude | Acceptable use rules exclude compiling marketing lists. [Source](https://www.peeringdb.com/aup) |
| 37 | Blocklist.de | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 38 | DShield API | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 39 | FireHOL IP Lists | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 40 | OpenCellid: Database of Cell Towers | Unknown | Exclude | Infrastructure or reputation data, no company roster. No service test. |
| 41 | Flickr Hive Mind | Unknown | Exclude | Media or community listings without a reliable employer link. |
| 42 | Exiv2 (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 43 | Apache Tika (T) | Local flag | Utility | Document parser. No anonymous feed implied. [Source](https://tika.apache.org/) |
| 44 | Fediverse Observer | Key advertised | Exclude | Server directory, not employer records. [Source](https://api.fediverse.observer/dashboard) |
| 45 | Masto (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 46 | SteamOSINT (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 47 | VK | Unknown | Exclude | Media or community listings without a reliable employer link. |
| 48 | Delicious | Unknown | Exclude | Media or community listings without a reliable employer link. |
| 49 | Tosint (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 50 | PeekYou | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 51 | FamilySearch.org | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 52 | My Registry | Unknown | Exclude | Personal identifiers or personal records do not establish business employment. |
| 53 | Phone Validator | Account | Hold | Number lookup is not a free bulk company source. [Source](https://phonevalidator.com/ApiDoc/V2/) |
| 54 | Numspy (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 55 | Caselaw Access Project | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 56 | CourtListener | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 57 | Free Law RECAP Archive | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 58 | US Patent Office Search | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 59 | Political MoneyLine | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 60 | Influence Explorer | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 61 | US Federal Election Commission | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 62 | Every Politician | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 63 | The World Bank Open Data Catalog | Open indicators | Exclude | Aggregate statistics only. This does not confirm catalog API access. [Source](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392) |
| 64 | Companies House (R) | Key required | Exclude | Same UK registry across three entries. API needs credentials. Government excluded. [Source](https://developer.company-information.service.gov.uk/) |
| 65 | OpenOwnership | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 66 | ICIJ Offshore Leaks Database | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 67 | EveryPolitician | Unknown | Exclude | Court, government, political or ownership records outside the pilot. |
| 68 | SEC.gov - EDGAR | Open per docs | Exclude | Public EDGAR data API, separate from filing submission. Government excluded. [Source](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) |
| 69 | UK Companies | Key required | Exclude | Same UK registry across three entries. API needs credentials. Government excluded. [Source](https://developer.company-information.service.gov.uk/) |
| 70 | LittleSis | Challenge | Hold | Relationship research only. Documentation request returned access denied. No API test. [Source](https://littlesis.org/api) |
| 71 | Companies House | Key required | Exclude | Same UK registry across three entries. API needs credentials. Government excluded. [Source](https://developer.company-information.service.gov.uk/) |
| 72 | VAT Number Validation | Unknown | Exclude | Checks a known VAT number. No company discovery. Government excluded. |
| 73 | NHTSA Vehicle API | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 74 | OpenAIP World Aeronautical Database | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 75 | Velocity (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 76 | Global Fishing Watch | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 77 | Velocity (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 78 | Deutsche Bahn Open-Data-Portal (German) | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 79 | OpenRailwayMap | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 80 | Satellite Tracking | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 81 | Astrometry | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 82 | Hyperlapse (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 83 | beaconDB | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 84 | Google Maps | Key and billing | Hold | Places API requires billing and credentials. [Source](https://developers.google.com/maps/documentation/places/web-service/usage-and-billing) |
| 85 | Bing Maps | Basic retired | Hold | Microsoft retired free Basic accounts. [Source](https://learn.microsoft.com/en-us/bingmaps/getting-started/google-maps-to-bing-maps-migration-guide/why-bing-maps) |
| 86 | OpenStreetMap | Open bulk tested | Adopt | Same OSM listing. Anonymous Geofabrik regional PBF headers returned 200. Separate ODbL store. [Source](https://download.geofabrik.de/europe/liechtenstein/) |
| 87 | Google Earth Overlays | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 88 | Yandex.Maps | Key required | Hold | Service-specific map credentials. [Source](https://yandex.com/maps-api/docs/developer/index.html) |
| 89 | Google Earth | Registration | Exclude | Earth Engine requires project registration. Imagery is not a roster. [Source](https://developers.google.com/earth-engine/guides/access) |
| 90 | OpenStreetMap | Open bulk tested | Adopt | Same OSM listing. Anonymous Geofabrik regional PBF headers returned 200. Separate ODbL store. [Source](https://download.geofabrik.de/europe/liechtenstein/) |
| 91 | Overpass Turbo | HTTP 502 | Hold | Overpass status unavailable during check. Same OSM origin. Use regional files instead. [Source](https://wiki.openstreetmap.org/wiki/Overpass_API) |
| 92 | OpenStreetCam | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 93 | LandsatLook Viewer | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 94 | MapQuest | Key required | Hold | Account and key required. [Source](https://developer.mapquest.com/documentation) |
| 95 | Wayback Imagery | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 96 | Google | Key required | Hold | Custom Search needs API credentials. [Source](https://developers.google.com/custom-search/v1/overview) |
| 97 | Bing | Retired API | Exclude | Bing Search APIs retired in 2025. [Source](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement) |
| 98 | Yahoo Advanced Web Search | Unknown | Hold | Search UI only evaluated as a way to find primary publishers. No anonymous bulk rights established. |
| 99 | Yandex | Unknown | Hold | Search UI only evaluated as a way to find primary publishers. No anonymous bulk rights established. |
| 100 | Baidu | Unknown | Hold | Search UI only evaluated as a way to find primary publishers. No anonymous bulk rights established. |
| 101 | Bielefeld Academic Search Engine | Unknown | Exclude | Academic or library coverage outside the pilot. |
| 102 | PubMed - National Center for Biotechnology Information | Unknown | Exclude | Academic or library coverage outside the pilot. |
| 103 | Open Library | Unknown | Exclude | Academic or library coverage outside the pilot. |
| 104 | dorksearch.com | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 105 | Discord Bot List | Unknown | Exclude | Media or community listings without a reliable employer link. |
| 106 | ReconXplorer (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 107 | Top.gg | Unknown | Exclude | Media or community listings without a reliable employer link. |
| 108 | Google Groups Search | Unknown | Exclude | Media or community listings without a reliable employer link. |
| 109 | Common Crawl | Open index tested | Exclude | Collection list returned JSON without credentials. Terms section 2(l) excludes separate personal harvesting. [Source](https://commoncrawl.org/terms-of-use) |
| 110 | Internet Archive: Wayback Machine | Open lookup tested | Hold | Anonymous example.com availability request returned JSON. Historical snapshots cannot prove a current role. [Source](https://archive.org/wayback/available?url=example.com) |
| 111 | Waybackpack (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 112 | Visual Genome | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 113 | TV Closed Caption Search | Unknown | Exclude | Transport, imagery, location or media data with no suitable employer feed. |
| 114 | Bing Translate | Credentials | Utility | Translator service, no roster. [Source](https://learn.microsoft.com/en-us/azure/cognitive-services/translator/quickstart-translator) |
| 115 | Google Translate | Credentials | Utility | Cloud Translation requires authentication. [Source](https://docs.cloud.google.com/translate/docs/authentication) |
| 116 | Riot.im - Communicate, your way (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 117 | MobSF | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 118 | Frida | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 119 | Reddit Deep Web | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 120 | Reddit Onions | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 121 | Reddit Darknet | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 122 | TorBot | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 123 | Ahmia | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 124 | eBay | OAuth | Hold | Marketplace API needs tokens and sellers may be individuals. [Source](https://developer.ebay.com/support/knowledge-base/5075) |
| 125 | JS Beautifier | Unknown | Exclude | Formatting, presentation, AI or synthetic data. No employer source. |
| 126 | SpiderMonkey (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 127 | CyberChef | Unknown | Exclude | Formatting, presentation, AI or synthetic data. No employer source. |
| 128 | OSRFramework (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 129 | PhoneInfoga (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 130 | WasItAI | Unknown | Exclude | Formatting, presentation, AI or synthetic data. No employer source. |
| 131 | Microsoft Copilot | Unknown | Exclude | Formatting, presentation, AI or synthetic data. No employer source. |
| 132 | Ollama | Local option | Utility | Optional local inference only. No source or hosted access assumed. [Source](https://docs.ollama.com/quickstart) |
| 133 | #totalhash | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 134 | Jotti's Malware Scanner | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 135 | Ghidra (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 136 | Jager | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 137 | ThreatPinch Lookup | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 138 | ThreatIngestor (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 139 | OpenPhish | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 140 | PhishTank | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 141 | PhishStats | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 142 | Malware Information Sharing Platform | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 143 | FireHOL IP Lists | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 144 | Mitre TTPs | Unknown | Exclude | Unrelated security or discussion resource. No service test. |
| 145 | Random User Generator | Unknown | Exclude | Formatting, presentation, AI or synthetic data. No employer source. |
| 146 | Forensic OSINT (T) | Local flag | Exclude | Installation marker only. No eligible public company feed identified. |
| 147 | Timeline JS3 | Unknown | Exclude | Formatting, presentation, AI or synthetic data. No employer source. |
