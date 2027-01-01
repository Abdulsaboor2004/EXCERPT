// Runs only inside the networkless Bubblewrap sandbox, except explicit local CDP.
const fs = require("node:fs");
const [url, html, engine, limit] = JSON.parse(fs.readFileSync(0, "utf8"));
function executable() {
  const dir = fs.readdirSync("/browsers").find(n => /^chromium_headless_shell-\d+$/.test(n));
  return "/browsers/" + dir + "/chrome-headless-shell-linux64/chrome-headless-shell";
}
async function playwright() {
  const { chromium } = require("playwright");
  const browser = engine === "cdp"
    ? await chromium.connectOverCDP("ws://127.0.0.1:9222/", {timeout: 3000})
    : await chromium.launch({chromiumSandbox: true, timeout: 5000});
  try {
    const context = await browser.newContext({
      offline: true, serviceWorkers: "block", acceptDownloads: false
    });
    try {
      const page = await context.newPage();
      let served = false;
      let moved = false;
      await context.route("**/*", route => {
        const request = route.request();
        if (!served && request.isNavigationRequest() && request.url() === url) {
          served = true;
          return route.fulfill({status: 200, contentType: "text/html; charset=utf-8", body: html});
        }
        if (request.isNavigationRequest() && request.frame() === page.mainFrame()) moved = true;
        return route.abort();
      });
      await page.goto(url, {waitUntil: "domcontentloaded", timeout: 3500});
      await page.waitForTimeout(300);
      const content = await page.content();
      if (!served || moved || page.url() !== url || context.pages().length !== 1)
        throw new Error("Invalid navigation");
      return content;
    } finally { await context.close(); }
  } finally { await browser.close(); }
}
async function puppeteer() {
  const browser = await require("puppeteer-core").launch({
    executablePath: executable(), headless: "shell", pipe: true, timeout: 5000,
    args: ["--disable-dev-shm-usage"]
  });
  try {
    const page = await browser.newPage();
    let served = false, moved = false;
    await page.setRequestInterception(true);
    page.on("request", request => {
      if (!served && request.isNavigationRequest() && request.url() === url) {
        served = true;
        return request.respond({contentType: "text/html; charset=utf-8", body: html});
      }
      if (request.isNavigationRequest()) moved = true;
      return request.abort();
    });
    await page.goto(url, {waitUntil: "domcontentloaded", timeout: 3500});
    await new Promise(resolve => setTimeout(resolve, 300));
    if (!served || moved || page.url() !== url || (await browser.pages()).length > 2)
      throw new Error("Invalid navigation");
    return await page.content();
  } finally { await browser.close(); }
}
async function selenium() {
  const chrome = require("selenium-webdriver/chrome");
  const service = new chrome.ServiceBuilder("/browsers/chromedriver-linux64/chromedriver").build();
  const options = new chrome.Options().setChromeBinaryPath(executable())
    .addArguments("--headless", "--disable-dev-shm-usage", "--remote-debugging-pipe");
  const driver = chrome.Driver.createSession(options, service);
  try {
    await driver.sendDevToolsCommand("Network.enable", {});
    await driver.sendDevToolsCommand("Network.setBlockedURLs", {urls: ["*"]});
    await driver.executeScript("document.open();document.write(arguments[0]);document.close()", html);
    await driver.sleep(300);
    if (!["about:blank", "data:,"].includes(await driver.getCurrentUrl()) ||
        (await driver.getAllWindowHandles()).length !== 1) throw new Error("Invalid navigation");
    return await driver.getPageSource();
  } finally { await driver.quit(); }
}
const run = {playwright, cdp: playwright, puppeteer, selenium}[engine];
run().then(content => {
  if (!content || Buffer.byteLength(content) > limit) throw new Error("Invalid output");
  process.stdout.write(content);
}).catch(() => { process.exitCode = 1; });
