// Run against the demo instance only. Requires Playwright and Chromium or Chrome.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.join(__dirname, "..");
async function walkthrough(browser, locale) {
  const page = await browser.newPage({ acceptDownloads: false, viewport: { width: 1600, height: 980 } });
  try {
    page.setDefaultTimeout(15000);
    const errors = [];
    await page.route("**/files/pdfs/**", route => {
      errors.push("Unexpected PDF download for local upload");
      return route.abort();
    });
    page.on("pageerror", err => errors.push(err.message));
    const capture = async name => {
      await page.mouse.move(0, 0);
      await page.screenshot({
        animations: "disabled",
        path: path.join(root, "docs/screenshots", name + (locale === "en" ? "-en" : "") + ".png")
      });
    };
    const fit = () => page.waitForFunction(() => {
      const stage = document.querySelector(".pdf-stage");
      const canvas = stage?.querySelector("canvas");
      if (!canvas?.width || !stage.clientWidth) return false;
      const gap = stage.clientWidth - canvas.clientWidth;
      return gap >= 35 && gap < 45 && stage.scrollWidth <= stage.clientWidth;
    });
    const click = title => page.getByTitle(title, {exact:true}).click();
    await page.goto("http://127.0.0.1:3000", {waitUntil:"networkidle"});
    if (locale === "en") await page.locator(".lang-switch").click();
    await page.locator(`html[lang="${locale}"]`).waitFor();
    await capture("01-workspace");
    await page.locator('.agent-composer input[type=file]').setInputFiles(path.join(root, "examples/papers/field-study.pdf"));
    await page.locator(".starter-chip").first().waitFor();
    await fit();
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
    await page.locator(".session-select").waitFor();
    await fit();
    await capture("03-citation");
    await click("LLM settings");
    await page.locator(".settings-body select").first().waitFor();
    await capture("04-settings");
    await page.keyboard.press("Escape");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator(".mobile-pane-tab").nth(1).click();
    await page.locator(".agent-messages").evaluate(el => { el.scrollTop = el.scrollHeight; });
    await capture("06-mobile-chat");
    await evidence.click();
    await fit();
    await page.locator(".highlight").waitFor();
    await capture("07-mobile-reader");
    await page.setViewportSize({ width: 1600, height: 980 });
    for (const pane of ["paper library", "PDF reader"]) {
      await click("Hide " + pane);
      await click("Show " + pane);
      const bar = page.locator('[title="Drag to resize ' + pane + '"]');
      const b = await bar.boundingBox();
      await page.mouse.move(b.x + b.width / 2, b.y + 25);
      await page.mouse.down();
      await page.mouse.move(b.x - (pane === "PDF reader" ? 110 : 32), b.y + 25, {steps:8});
      await page.mouse.up();
      assert(Math.abs((await bar.boundingBox()).x - b.x)>10, pane);
    }
    for (const [file, question, anchor, selector, value, screenshot] of [
      ["technical-brief.docx", "What was the DOCX recall and median parse time?", "¶7",
        "#doc-block-7.highlighted .struct-table", "42 ms", "08-word"],
      ["experiment-notes.md", "How far did unverified claims fall?", "L7-10",
        "#doc-line-10.highlighted", "2.4 percent", "09-markdown"],
      ["harvest-log.txt", "How many crates were in the orchard harvest?", "L1-3",
        "#doc-line-2.highlighted", "310 crates", null]
    ]) {
      if (screenshot === "09-markdown") {
        await page.locator(".theme-switch").click();
        await page.locator('html[data-theme="obsidian"]').waitFor();
      }
      await page.locator('.agent-composer input[type=file]').setInputFiles(path.join(root, "examples/papers", file));
      await page.locator(".starter-chip").first().waitFor();
      await page.locator(".composer-input").fill(question);
      await page.locator(".send-button").click();
      await page.locator("article.assistant .inline-citation-btn").filter({hasText:anchor}).first().click();
      const highlighted = page.locator(selector);
      await highlighted.waitFor();
      assert.ok((await highlighted.innerText()).includes(value));
      await page.locator(".anchor-map-item").filter({hasText:anchor}).first().click();
      await highlighted.waitFor();
      if (screenshot) {
        await page.locator(".session-select").waitFor();
        await highlighted.scrollIntoViewIfNeeded();
        await capture(screenshot);
      }
    }
    assert.deepEqual(errors, []);
    console.log("PASS", locale, "upload, PDF canvas, SSE, page 2, highlight, repeat navigation, both panels, settings, mobile, Word table, Markdown, TXT, theme");
  } finally { await page.context().close(); }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, args: ["--disable-extensions"] });
  try {
    for (const locale of ["zh-CN", "en"]) await walkthrough(browser, locale);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode=1; });
