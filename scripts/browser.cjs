// Run against the demo instance only. Requires Playwright and Chromium or Chrome.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.join(__dirname, "..");
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, args: ["--disable-extensions"] });
  try {
    const page = await browser.newPage({ viewport: { width: 1600, height: 980 } });
    page.setDefaultTimeout(15000);
    const errors = [];
    await page.route("**/files/pdfs/**", route => {
      errors.push("Unexpected PDF download for local upload");
      return route.abort();
    });
    page.on("pageerror", err => errors.push(err.message));
    const capture = name => page.screenshot({ path: path.join(root, "docs/screenshots", name + ".png") });
    const click = title => page.getByTitle(title, {exact:true}).click();
    await page.goto("http://127.0.0.1:3000", {waitUntil:"networkidle"});
    await capture("01-workspace");
    await page.locator('.agent-composer input[type=file]').setInputFiles(path.join(root, "examples/papers/field-study.pdf"));
    await page.waitForSelector("canvas");
    await page.waitForFunction(() => document.querySelector("canvas")?.width > 350);
    await capture("02-reading");
    await page.locator(".composer-input").fill("What was the retrieval precision?");
    await page.locator(".send-button").click();
    const evidence = page.locator(".evidence-card").filter({hasText:"Page 2"}).first();
    await evidence.click();
    await page.waitForSelector(".highlight");
    await page.waitForFunction(() => document.querySelector(".reader-pane-wrap").innerText.includes("2 / 6") &&
      document.querySelector(".reader-pane-wrap").textContent.includes("87 percent"));
    await click("Previous page");
    await page.waitForFunction(() => document.querySelector(".reader-pane-wrap").innerText.includes("1 / 6"));
    await click("Hide PDF reader");
    await evidence.click();
    await page.waitForSelector(".reader-open .highlight");
    await page.waitForFunction(() => document.querySelector(".reader-pane-wrap").textContent.includes("87 percent"));
    await capture("03-citation");
    for (const pane of ["paper library", "PDF reader"]) {
      await click("Hide " + pane);
      await click("Show " + pane);
      const bar = page.locator('[title="Drag to resize ' + pane + '"]');
      const b = await bar.boundingBox();
      await page.mouse.move(b.x + b.width / 2, b.y + 25);
      await page.mouse.down();
      await page.mouse.move(b.x + 70, b.y + 25,{steps:8});
      await page.mouse.up();
      assert(Math.abs((await bar.boundingBox()).x - b.x)>10, pane);
    }
    await click("LLM settings");
    await page.waitForSelector(".settings-body");
    await capture("04-settings");
    assert.deepEqual(errors, []);
    console.log("PASS upload, PDF canvas, SSE, page 2, highlight, repeat navigation, both panels, settings");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode=1; });
