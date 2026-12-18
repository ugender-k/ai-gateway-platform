const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_BIN,
  });
  try {
    for (const width of [390, 1280]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(
        process.env.SITE_URL || pathToFileURL("portfolio/index.html").href,
      );
      page.setDefaultTimeout(6000);
      const text = (id) => page.locator("#" + id).innerText();
      assert.match(await text("decision"), /Selected 7B/);
      await page.uncheck("#lg");
      assert.match(await text("decision"), /No feasible/);
      await page.check("#lg");
      await page.selectOption("#example", { index: 1 });
      assert.match(await text("prompt"), /321/);
      await page.click("#path button:nth-child(3)");
      assert.match(await text("component"), /Redis/);
      await page.selectOption("#trial", "5");
      assert.match(await text("times"), /256.526/);
      await page.check("#stream");
      assert.match(await text("bursts"), /4045/);
      for (const n of ["1", "10", "50", "100", "250", "500", "1000"])
        await page.selectOption("#width", n);
      for (const cap of ["128", "512"]) {
        await page.selectOption("#cap", cap);
        for (const n of ["1", "2", "4", "8", "16"])
          await page.selectOption("#workers", n);
      }
      await page.click("#race");
      await page.click("#crash");
      assert.match(await text("ledger"), /reconciliation/);
      await page.click("#reset");
      await page.click("#race");
      await page.click("#settle");
      assert.match(await text("ledger"), /Nine/);
      await page.selectOption("#incident", { index: 2 });
      assert.match(await text("incidentResult"), /503/);
      const card = page.locator("terminal-replay");
      const first = card.locator("#output > :first-child");
      const last = card.locator("#output > :last-child");
      const button = card.locator("#play");
      const bounds = await card.boundingBox();
      const link = await page.locator("#demo > a").boundingBox();
      const gap = link.y - bounds.y - bounds.height;
      assert.ok(gap >= 0 && gap <= 12);
      await button.click();
      await last.waitFor({ state: "hidden" });
      await first.waitFor({ state: "visible" });
      await button.click();
      assert.equal(await button.innerText(), "Play");
      assert.equal((await card.boundingBox()).height, bounds.height);
      await button.click();
      assert.equal(await button.innerText(), "Pause");
      await card.locator("#end").click();
      assert.match(await last.innerText(), /All four checks passed/);
      assert.equal(await last.isVisible(), true);
      await page.locator("#demo > a").click();
      await button.click();
      await last.waitFor({ state: "hidden" });
      await first.waitFor({ state: "visible" });
      await page.goBack();
      assert.equal(await page.locator("math").count(), 4);
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
      assert.deepEqual(errors, []);
      console.log("Verified MeterLatch at", width);
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
