// One offline document in a disposable browser. No remote resources or user profile.
const { chromium } = require("playwright");
const [url, html] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));

async function run() {
  const browser = await chromium.launch({ chromiumSandbox: true, timeout: 5000 });
  try {
    const context = await browser.newContext({
      offline: true, serviceWorkers: "block", acceptDownloads: false
    });
    const page = await context.newPage();
    let served = false;
    let moved = false;
    await context.route("**/*", route => {
      const request = route.request();
      if (!served && request.isNavigationRequest() && request.url() === url) {
        served = true;
        return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: html });
      }
      if (request.isNavigationRequest() && request.frame() === page.mainFrame()) moved = true;
      return route.abort();
    });
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 3500 });
    await page.waitForTimeout(300);
    const output = await page.content();
    if (!served || moved || page.url() !== url || context.pages().length !== 1 ||
        Buffer.byteLength(output) > 2000000) throw new Error("Invalid capture");
    process.stdout.write(output);
  } finally {
    await browser.close();
  }
}
run().catch(() => { process.exitCode = 1; });
