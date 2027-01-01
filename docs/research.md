# Research a public company

Run from the repository root. This command never opens the lead store. Use a company name and a known website. Check publisher permissions before enabling a network source.

```sh
python -m excerpt research "Example PLC" --domain example.com
python -m excerpt research "Example PLC" --directory data/ror/companies.sqlite
python -m excerpt research "Example PLC" --gazette --crawl-indexes
python -m excerpt research "Example PLC" --domain example.com --common-crawl data/sample.cdxj.gz
```

- The default output contains manual Google links scoped to public directories and case portals. A domain adds two employer searches. Only opening a link sends the query to Google. Stretto returned HTTP 403 during the pilot, so leave it for manual review.
- Repeat `--directory` to read completed OSM, ROR or Overture snapshots. Each returns up to ten name substring matches with attribution. A supplied domain must also match exactly.
- `--gazette` sends the quoted name to [The Gazette](https://www.thegazette.co.uk/data). It checks the first ten corporate insolvency results, accepts exact company titles ignoring case and whitespace, and returns deduplicated notice links, dates and codes. Check the legal entity and read the notice before drawing conclusions. The output never creates signals, contact records or employment evidence.
- `--crawl-indexes` lists ten recent Common Crawl releases directly. The live search endpoint disallowed the pilot query. Use an authorized local [CDXJ](https://commoncrawl.org/cdxj-index) or JSON-lines subset with URL, timestamp, status and MIME. Input can be gzip compressed. The limit is 128 MiB before and after decompression and 64 KiB per line. Only successful HTTPS HTML captures of known team or about routes on the supplied host and its www alias qualify. Keep the latest timestamp per URL for up to 100 distinct pages. No archive bodies are fetched.
- `--website --domain example.com` runs the existing live website check. Add `--playwright PATH` with a trusted [local runtime](field-checks.md) for a single offline comparison of eligible inline JavaScript. Comparison counts never increase accepted employment.
- Install `python -m pip install -r requirements-research.txt` for `--crawlee`. The in-memory queue schedules one requested online source at a time with no automatic retry. EXCERPT owns all HTTPS requests and counts attempts, including robots checks. Inspect each source status, since a blocked source may coexist with a successful one.

Use only organization-level information. Keep search results private. [Credits and usage restrictions](../CREDITS.md) apply.

## PDF source catalogs

[Hoop Interactive](https://hoopinteractive.com/lead-sources/) offers its 117-source PDF through a name and email form. The pilot operator supplied a local copy. The 117 distinct links on pages 7–27 represented 116 normalized domains. The general PDF scanner also found supporting links outside the numbered list. With a permitted local copy, run `python -m excerpt research "Example PLC" --source-pdf data/catalog.pdf`. Linux Bubblewrap, util-linux and Poppler utilities are required. Two offline passes read text URLs and link annotations from up to 8 MiB of PDF input. The output contains only deduplicated HTTPS domains for review. Paths, queries, names, case text and contact details are excluded. No links are followed automatically. Scanned images need separate OCR. A domain still requires a publisher and usage review before integration.
