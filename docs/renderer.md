# Optional roster rendering

Static extraction remains the default. Enable the [renderer settings](../examples/renderer.toml) in a reviewed staff TOML file. A runtime path is resolved relative to that file.

```toml
[renderer]
enabled = true
mode = "docker"
image = "ghcr.io/context-dot-dev/blood-browser"
timeout_seconds = 15
max_html_bytes = 2000000
runtime = "../data/phase12/browser"
fallback = "playwright"
```

Only the staff worker runs this adapter. It checks the public HTTPS roster through the normal DNS pin, robots rules, delays, size limits and redirect stops. A permitted about, team or leadership route with a short JavaScript shell and zero candidate labels can be replayed. Static metadata and embedded team labels are checked first. Use the existing website qualification and declared sitemap search to identify routes, then review any proposed staff URL. A direct roster URL can also come from a reviewed operator mapping.

Browsers receive an in-memory copy of the approved response. They cannot download additional publisher assets, invoke remote APIs or access private profiles. External-only bundles will often remain empty. Login, challenge, oversize and access stops do not advance to a second browser. A renderer failure, timeout or empty result can use one configured Chromium fallback within the remaining page budget. Docker cleanup has a separate two-second ceiling. No fallback runs when its runtime is absent.

Only the static response supplies shared company contact candidates. Rendered role labels still require a unique same-host biography and the usual matching name and role before acceptance. The daily per-employer biography limit remains 0–12, default 6. Seven-day proof expiry and suppression remain in the worker.

## Blood runtimes

- **Docker** needs a compatible CPU and pre-pulled image. Run `docker pull ghcr.io/context-dot-dev/blood-browser`. For repeatable deployments, use an image digest. Each invocation uses a disposable non-root container with no network, no host volumes, a read-only root, temporary memory storage, 512 MiB, one CPU and 96 processes. The CLI checks the final document location. The literal HTML argument in Docker and emulated mode has a 120,000-byte input limit. Larger eligible shells can use the Chromium fallback.
- **CDP** needs a dedicated isolated Blood server. For [the no-port sidecar](../compose.blood.yaml), build the helper with `docker build -f Dockerfile.cdp -t excerpt-cdp:local .`, then run `docker compose -f compose.blood.yaml up -d`. Set `mode = "cdp"` and `cdp_sidecar = true`. The disposable client joins only that container's network namespace. Shut down using `docker compose -f compose.blood.yaml down`. With `cdp_sidecar = false`, the operator supplies a dedicated isolated Blood endpoint on loopback port 9222 and a trusted Node runtime with Playwright. Never point this at an interactive browser. The client uses a fresh, offline context with a single response and aborted secondary requests.
- **Emulated** is an experimental Linux alternative on x86-64 without AVX2. Set `mode = "emulated"` and provide trusted executables named `blood-browser` and `qemu-x86_64` in the runtime. A networkless Bubblewrap sandbox runs the Blood CLI under QEMU with systemd resource limits. Native Blood failed with SIGILL on the pilot CPU. Under emulation the CLI worked, while a CDP child process failed with SIGILL. Docker was unavailable on this host. No native Docker or CDP success is claimed.

## Chromium fallback and worker limits

On Linux, provide Node, a systemd user manager, Bubblewrap and a trusted runtime with separate `node_modules` and `browsers` directories. For example, inside an empty runtime directory with npm available.

```sh
npm install --ignore-scripts --save-exact playwright@1.58.1 puppeteer-core@24.37.2 selenium-webdriver@4.40.0
PLAYWRIGHT_BROWSERS_PATH="$PWD/browsers" ./node_modules/.bin/playwright install chromium --only-shell
```

For Selenium install the matching ChromeDriver for Testing under `browsers/chromedriver-linux64/chromedriver`. The tested Linux x64 browser and driver were 145.0.7632.6. Choose `playwright`, `puppeteer`, `selenium`, `rotate` or `none`. Rotation assigns one fallback deterministically by employer URL. Use PostgreSQL and `--workers 2` for two independent employer jobs. Each fallback uses its own transient sandbox capped at 768 MiB and one CPU. The replay has no access to the host home directory. Keep only browser dependencies in the runtime.

## Observe yield

`excerpt --config your-staff.toml metrics` exposes the latest render per source within 24 hours. Static counts are zero by design. Look for attempts, added labels and links by engine, failures, timeouts, elapsed milliseconds and the final status. The URL digest and compact counters also prevent duplicate replay for 24 hours, including failures. Expired entries are pruned on the next eligible render. A cached attempt never replays stale evidence. Raw HTML, names and individual links are absent from the cache.

In a two-worker, two-employer synthetic PostgreSQL exercise, both isolated emulated Blood executions returned a label and a biography link. Only the independently matching biography was accepted. With Docker absent, three parallel synthetic employer jobs recorded Blood failures and recovered one linked label each through Playwright, Puppeteer and Selenium. One biography matched and two disagreed. This exercise measures functional behavior, not live source yield.
