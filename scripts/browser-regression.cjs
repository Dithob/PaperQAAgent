// Run with the offline demo (scripts/start.ps1 -Production), Playwright and Chromium.
// Optional WEB_TEST_OUTPUT writes screenshots outside the documentation directory.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

async function checkWorkspace(page, capture) {
  const find = selector => page.locator(selector);
  const select = find(".session-select");
  const reset = find(".agent-header-actions button");
  const input = find(".composer-input");
  const ready = () => find('.agent-messages[aria-busy="false"]').waitFor();
  const tab = name => find(".mobile-pane-tab").nth(name).click();
  const ask = async text => {
    const n = await find("article.assistant").count();
    await input.fill(text);
    await find(".send-button").click();
    await find("article.assistant .answer-text").nth(n).waitFor();
    await find(".composer-input:enabled").waitFor();
  };
  const first = "What was the retrieval precision?";
  const second = "Median search latency?";
  await page.setViewportSize({ width: 390, height: 844 });
  await find('.agent-composer input[type=file]').setInputFiles(
    path.resolve(__dirname, "../examples/papers/field-study.pdf")
  );
  await find(".starter-chip").first().waitFor();
  await ask(first);
  await find(".evidence-card").first().waitFor();
  assert.equal(await find(".main-grid").getAttribute("data-mobile-pane"), "agent");
  await capture("mobile-chat");
  await find("article.assistant .inline-citation-btn").first().click();
  await find(".highlight").waitFor();
  const fitted = () => page.waitForFunction(() => {
    const stage = document.querySelector(".pdf-stage");
    const canvas = stage.querySelector("canvas");
    return stage.clientWidth > 0 && canvas.width > 0 && canvas.clientWidth <= stage.clientWidth - 35 &&
      stage.clientWidth - canvas.clientWidth < 45 && stage.scrollWidth <= stage.clientWidth;
  });
  await fitted();
  await capture("mobile-reader");
  const zoom = find(".zoom-readout");
  const initial = await zoom.innerText();
  await page.getByTitle("Zoom in", { exact: true }).click();
  const manual = await zoom.innerText();
  assert.notEqual(manual, initial);
  await tab(1);
  await tab(2);
  assert.equal(await zoom.innerText(), manual);
  await page.getByTitle("Fit width", { exact: true }).click();
  await fitted();
  await tab(1);
  console.log("PASS mobile answer, explicit citation, hidden reader fit, manual zoom");

  await select.locator("option").nth(1).waitFor({ state: "attached" });
  const id1 = await select.inputValue();
  assert.ok(id1);
  await reset.click();
  assert.equal(await select.inputValue(), "");
  assert.equal(await find(".highlight").count(), 0);
  await select.selectOption(id1);
  await ready();
  assert.equal(await find(".user .answer-text").first().innerText(), first);
  await reset.click();
  await ask(second);
  await select.locator("option").nth(2).waitFor({ state: "attached" });
  const id2 = await select.inputValue();
  assert.ok(id2 && id1 !== id2);

  for (const lang of ["zh-CN", "en"]) {
    if (lang === "en") await find(".lang-switch").click();
    await find('html[lang="' + lang + '"]').waitFor();
    for (const width of [320, 390, 720, 721, 800, 1120, 1121, 1200, 1280, 1366, 1600]) {
      await page.setViewportSize({ width, height: 800 });
      const issues = await page.evaluate(() => {
        const el = selector => document.querySelector(selector);
        const box = selector => el(selector).getBoundingClientRect();
        const pane = box(".agent-pane");
        const problems = [];
        for (const selector of [".agent-header", ".agent-messages", ".agent-thread", ".topbar", ".agent-composer"]) {
          if (el(selector).scrollWidth > el(selector).clientWidth + 1) problems.push(selector);
        }
        for (const selector of [".session-select", ".send-button", ".agent-header-actions button"]) {
          const rect = box(selector);
          if (!rect.width || rect.left < pane.left || rect.right > pane.right || rect.bottom > innerHeight ||
              !el(selector).contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2))) {
            problems.push(selector);
          }
        }
        if (box(".topbar").bottom > pane.top) problems.push("header overlap");
        return problems;
      });
      if ([320, 390, 721, 1121, 1280, 1600].includes(width)) await capture(lang + "-" + width);
      assert.deepEqual(issues, [], lang + " " + width + "px " + issues.join(", "));
    }
  }
  console.log("PASS 22 viewport/language combinations with multiple conversations");

  // Hold a response until the next action has completed, independent of machine speed.
  const historyUrl = "**/sessions/" + id1 + "/messages?*";
  const delayHistory = async () => {
    const held = Promise.withResolvers();
    await page.route(historyUrl, route => held.resolve(route), { times: 1 });
    await select.selectOption(id1);
    const route = await held.promise;
    assert.ok(await input.isDisabled());
    return async () => {
      const done = page.waitForResponse(historyUrl);
      await route.continue();
      await (await done).finished();
      await paint(page);
    };
  };
  const release = await delayHistory();
  await select.selectOption(id2);
  await ready();
  await release();
  assert.equal(await select.inputValue(), id2);
  assert.equal(await find(".user .answer-text").first().innerText(), second);
  await capture("sessions");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route(historyUrl, route => route.abort(), { times: 1 });
  await select.selectOption(id1);
  await find(".notice-pill.tone-error").waitFor();
  await ready();
  assert.equal(await select.inputValue(), id2);
  assert.equal(await find(".user .answer-text").first().innerText(), second);
  await capture("session-failure");
  const sent = page.waitForRequest("**/chat/stream");
  await ask("Follow up?");
  assert.equal((await sent).postDataJSON().session_id, id2);
  const releaseNew = await delayHistory();
  await reset.click();
  await releaseNew();
  assert.equal(await select.inputValue(), "");
  assert.equal(await find("article.user").count(), 0);
  console.log("PASS single history, rapid switch, failed switch, follow-up target, reset during load");

  await page.setViewportSize({ width: 1500, height: 900 });
  await page.getByTitle("Hide PDF reader", { exact: true }).click();
  await ask("What was the retrieval precision? [p.99] [Page 2]");
  assert.equal(await find("article.user .inline-citation-btn").count(), 0);
  assert.ok(await find(".main-grid.reader-closed").count());
  await find(".evidence-card").first().click();
  await find(".page-jump-btn").click();
  await find(".page-jump-input").fill("99");
  await find(".page-jump-input").press("Enter");
  assert.equal(await find(".page-jump-btn").innerText(), "6 / 6");
  await page.getByTitle("Previous page").click();
  assert.equal(await find(".page-jump-btn").innerText(), "5 / 6");
  await capture("page-bounds");
  console.log("PASS user text, collapsed reader, page bounds and previous page");
}

async function paint(page) {
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
}

async function checkSettingsAndSearch(page, capture) {
  const find = selector => page.locator(selector);
  await page.reload({ waitUntil: "networkidle" });
  await find('html[lang="en"]').waitFor();
  const open = () => page.getByTitle("LLM settings").click();
  await open();
  const provider = find(".settings-body select").first();
  const key = find(".input-with-action input");
  const reveal = find(".input-action-btn");
  await provider.selectOption("ollama");
  await find(".settings-state.ok").waitFor();
  await find(".settings-actions .secondary-button").click();
  await find(".settings-state.idle").waitFor();
  assert.match(await find(".model-button").innerText(), /fallback/i);
  await capture("reset-model");
  await provider.selectOption("openai");
  await key.fill("demo-placeholder");
  assert.ok(!await page.evaluate(() => localStorage.getItem("qaagent.llmConfig.v1").includes("demo-placeholder")));
  await reveal.click();
  assert.equal(await key.getAttribute("type"), "text");
  await page.keyboard.press("Escape");
  await open();
  assert.equal(await key.getAttribute("type"), "password");
  await reveal.click();
  const test = "**/api/llm/test";
  const heldTest = Promise.withResolvers();
  await page.route(test, route => heldTest.resolve(route), { times: 1 });
  await find(".settings-actions .primary-button").click();
  const oldTest = await heldTest.promise;
  await provider.selectOption("deepseek");
  assert.equal(await key.getAttribute("type"), "password");
  await key.fill("new-placeholder");
  await page.route(test, route => route.fulfill({ json: { ok: true, message: "current" } }), { times: 1 });
  await find(".settings-actions .primary-button").click();
  await find(".test-result-banner.ok").waitFor();
  await oldTest.fulfill({ json: { ok: true, message: "old" } });
  await paint(page);
  assert.match(await find(".test-result-banner").innerText(), /current/);
  assert.match(await find(".notice-pill").innerText(), /current/);
  await reveal.click();
  await find(".settings-actions .secondary-button").click();
  assert.equal(await key.getAttribute("type"), "password");
  await page.keyboard.press("Escape");
  console.log("PASS language persistence, model reset, secret masking, stale connection results");

  const search = "**/api/papers/search?*";
  const results = title => ({ json: { results: [{ title, authors: [], sources: ["arxiv"] }], sources_status: [] } });
  for (const fail of [false, true]) {
    const heldSearch = Promise.withResolvers();
    await page.route(search, route => heldSearch.resolve(route), { times: 1 });
    await find(".quick-tag").first().click();
    const oldSearch = await heldSearch.promise;
    await page.route(search, route => route.fulfill(results(new URL(route.request().url()).searchParams.get("q"))),
      { times: 1 });
    await find(".quick-tag").nth(1).click();
    const title = find(".result-list .paper-title");
    await title.waitFor();
    const notice = await find(".notice-pill").innerText();
    if (fail) await oldSearch.abort();
    else await oldSearch.fulfill(results("old"));
    await paint(page);
    assert.equal(await title.innerText(), "citation verification LLM");
    assert.equal(await title.innerText(), await find(".search-row input").inputValue());
    assert.equal(await find(".notice-pill").innerText(), notice);
    assert.ok(await find(".search-row button").isEnabled());
  }
  console.log("PASS delayed search success and failure");
}

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH,
    args: ["--disable-extensions", "--disable-background-networking"]
  });
  const errors = [];
  const page = await browser.newPage({ acceptDownloads: false, viewport: { width: 1500, height: 900 } });
  const capture = name => process.env.WEB_TEST_OUTPUT &&
    page.screenshot({ path: path.join(process.env.WEB_TEST_OUTPUT, name + ".png") });
  page.setDefaultTimeout(10000);
  page.on("pageerror", error => errors.push(error.message));
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.hostname !== "127.0.0.1" || url.pathname.startsWith("/files/pdfs/")) {
      errors.push("Unexpected network request: " + url.origin + url.pathname);
      return route.abort();
    }
    return route.continue();
  });
  const timeout = setTimeout(() => {
    console.error("Browser regression timed out while waiting for a request or page action");
    process.exitCode = 1;
    void browser.close();
  }, 90000);
  try {
    await page.goto("http://127.0.0.1:3000", { waitUntil: "networkidle" });
    await checkWorkspace(page, capture);
    await checkSettingsAndSearch(page, capture);
    assert.deepEqual(errors, []);
    console.log("PASS no page errors or unexpected downloads");
  } catch (error) {
    if (!page.isClosed()) await capture("failure");
    throw error;
  } finally {
    clearTimeout(timeout);
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
