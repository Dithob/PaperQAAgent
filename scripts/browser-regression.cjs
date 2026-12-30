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

  await find(".lang-switch").click();
  await find('html[lang="zh-CN"]').waitFor();
  await ask("第一个具体是什么？");
  const followUp = find("article.assistant").last();
  await followUp.locator(".run-focus").waitFor();
  await followUp.locator("summary").click();
  assert.equal(await followUp.locator(".run-step.succeeded").count(), 5);
  await followUp.locator("summary").evaluate(el => el.scrollIntoView({ block: "center" }));
  await capture("run-progress");
  await followUp.locator(".format-previous").click();
  await find(".answer-table .inline-citation-btn").first().click();
  await find(".highlight").waitFor();
  assert.equal(await find("article.assistant").last().locator(".run-step").count(), 1);
  assert.ok(await find("article.user").evaluateAll((items) =>
    items.every(item => item.scrollHeight <= item.clientHeight + 1)));
  await capture("follow-up");
  await find('.agent-composer input[type=file]').setInputFiles(
    path.resolve(__dirname, "../examples/papers/experiment-notes.md")
  );
  await find(".starter-chip").first().waitFor();
  await find(".recent-paper-item").last().click();
  await find(".answer-table").waitFor();
  const preservedSession = await select.inputValue();
  await input.fill("unsent draft");
  const preview = find(".reader-preview-bar select");
  const sourceId = await preview.inputValue();
  await preview.selectOption({ index: 1 });
  assert.notEqual(await preview.inputValue(), sourceId);
  assert.equal(await input.inputValue(), "unsent draft");
  assert.equal(await select.inputValue(), preservedSession);
  await find(".answer-table .inline-citation-btn").first().click();
  await find(".highlight").waitFor();
  assert.equal(await preview.inputValue(), sourceId);
  assert.equal(await input.inputValue(), "unsent draft");
  await capture("reader-preview");
  console.log("PASS follow-up, table, reader preview, draft and citation return");

  await find(".lang-switch").click();
  await find('html[lang="en"]').waitFor();
  const stream = "**/chat/stream";
  const hold = Promise.withResolvers();
  await page.route(stream, route => hold.resolve(route), { times: 1 });
  await input.fill("Cancel this request");
  await find(".send-button").click();
  const pending = await hold.promise;
  await find(".agent-composer .danger-button").click();
  await input.waitFor();
  await find(".composer-input:enabled").waitFor();
  await pending.abort().catch(() => {});
  assert.match(await find("article.assistant").last().innerText(), /Generation stopped/);

  const partial = [
    { event: "plan_created", payload: { steps: ["retrieve_passages", "citation_verifier"] } },
    { event: "tool_started", payload: { name: "retrieve_passages" } },
    { event: "token", payload: { delta: "Unverified draft" } },
  ].map(event => "data: " + JSON.stringify(event) + "\r\n\r\n").join("");
  await page.route(stream, route => route.fulfill({
    contentType: "text/event-stream", body: partial,
  }), { times: 1 });
  await ask("Interrupted request");
  const interrupted = find("article.assistant").last();
  assert.match(await interrupted.innerText(), /stream closed before a final answer/);
  assert.equal(await interrupted.locator(".run-step.running").count(), 0);
  assert.equal(await interrupted.locator(".run-step.failed").count(), 1);
  assert.equal(await interrupted.locator(".run-step.skipped").count(), 1);
  console.log("PASS stop generation and incomplete SSE without a final answer");
}

async function checkProjects(page, capture) {
  const find = selector => page.locator(selector);
  const ask = async question => {
    const count = await find("article.assistant").count();
    await find(".composer-input").fill(question);
    await find(".send-button").click();
    await find("article.assistant").nth(count).locator(".comparison-table").waitFor();
    await find(".composer-input:enabled").waitFor();
  };
  await find(".lang-switch").click();
  await find(".create-project").click();
  await find(".project-create input").fill("多文档研究");
  await find(".project-create button").click();
  await find(".add-project-document").filter({hasText:"field-study"}).first().click();
  await find(".project-entry").first().waitFor();
  await find(".project-available summary").click();
  await find(".add-project-document").filter({hasText:"experiment-notes"}).first().click();
  await find(".project-scope span").nth(1).waitFor();
  const fs = require("node:fs");
  await find(".agent-composer input[type=file]").setInputFiles({
    name: "orchard-replica.pdf", mimeType: "application/pdf",
    buffer: fs.readFileSync(path.resolve(__dirname, "../examples/papers/field-study.pdf"))
  });
  await find(".project-scope span").nth(2).waitFor();
  // Pause delivery after a real tool_started frame, even when local retrieval
  // finishes before the browser's next paint. Release the untouched remainder.
  await page.evaluate(() => {
    const original = window.fetch;
    const pause = Promise.withResolvers();
    window.resumeResearch = pause.resolve;
    window.fetch = async (...args) => {
      if (!String(args[0]).includes("/chat/stream")) return original(...args);
      window.fetch = original;
      const response = await original(...args);
      const decoder = new TextDecoder();
      const encoder = new TextEncoder();
      let buffer = "";
      let released = false;
      const stream = new TransformStream({
        async transform(chunk, controller) {
          if (released) return controller.enqueue(chunk);
          buffer += decoder.decode(chunk, {stream:true});
          const index = buffer.indexOf("event: tool_started");
          const end = buffer.indexOf("\n\n", index);
          if (index < 0 || end < 0) return;
          controller.enqueue(encoder.encode(buffer.slice(0,end+2)));
          await pause.promise;
          controller.enqueue(encoder.encode(buffer.slice(end+2) + decoder.decode()));
          released = true;
        },
        flush(controller) {
          if (!released) controller.enqueue(encoder.encode(buffer + decoder.decode()));
        },
      });
      return new Response(response.body.pipeThrough(stream), {headers: response.headers});
    };
  });
  const planned = find(".research-plan").first();
  await find(".composer-input").fill("对比三篇论文的 retrieval precision 和实验结果");
  await find(".send-button").click();
  await planned.locator(".run-step.running").waitFor();
  assert.equal(await planned.locator(".run-step.waiting").count(), 6);
  assert.equal(await planned.locator("progress").getAttribute("value"), "0");
  assert.equal(await find(".notice-pill.tone-error").count(), 0);
  await capture("research-live");
  await page.evaluate(() => window.resumeResearch());
  await find(".composer-input:enabled").waitFor();
  await planned.locator("summary").click();
  await planned.locator(".succeeded[data-tool=verify_citations]").waitFor();
  assert.equal(await planned.locator(".run-step.running").count(), 0);
  assert.equal(await planned.locator("[data-tool=extract_experiment]").count(), 3);
  await planned.scrollIntoViewIfNeeded();
  await capture("research-plan");
  await planned.locator("summary").click();
  console.log("PASS live plan, waiting tasks, document tools, progress and final verification");
  const table = find(".comparison-table").first();
  assert.equal(await table.locator("tbody tr").count(), 3);
  const session = await find(".session-select").inputValue();
  assert.ok(session);
  const button = i => table.locator("tbody tr").nth(i).locator(".inline-citation-btn").first();
  const id = async i => button(i).getAttribute("data-source");
  const reader = find(".reader-preview-bar select");
  await find(".composer-input").fill("保留的草稿");
  for (const i of [0, 2, 1, 0]) {
    await button(i).click();
    await page.waitForFunction(id => document.querySelector(".reader-preview-bar select").value === id, await id(i));
    if (i === 1) await find(".struct-line-row.highlighted").first().waitFor();
    else await find(".highlight").waitFor();
    assert.equal(await find(".session-select").inputValue(), session);
    assert.equal(await find(".composer-input").inputValue(), "保留的草稿");
  }
  assert.notEqual(await id(0), await id(2));
  await table.scrollIntoViewIfNeeded();
  await capture("project-comparison");
  await ask("第三篇和第一篇的精度有什么差异？");
  const rows = find(".comparison-table").last().locator("tbody tr");
  assert.equal(await rows.count(), 2);
  assert.match(await rows.nth(1).innerText(), /D3/);
  await ask("那前者的实验结果呢？");
  assert.equal(await rows.count(), 1);
  assert.match(await rows.first().innerText(), /D3/);
  assert.equal(await reader.inputValue(), await id(0));
  await page.reload({waitUntil:"networkidle"});
  await find(".comparison-table").nth(2).waitFor();
  assert.equal(await find(".session-select").inputValue(), session);
  assert.equal(await find(".project-entry input:checked").count(), 3);
  await page.setViewportSize({width:390,height:844});
  await button(1).click();
  await find(".struct-line-row.highlighted").first().waitFor();
  assert.equal(await find(".main-grid").getAttribute("data-mobile-pane"),"reader");
  await find(".mobile-pane-tab").nth(1).click();
  assert.equal(await find(".session-select").inputValue(),session);
  await capture("project-mobile");
  await page.setViewportSize({width:1500,height:900});
  await find(".new-chat-btn").click();
  await find(".agent-composer input[type=file]").setInputFiles([
    { name: "metrics-a.txt", mimeType: "text/plain", buffer: Buffer.from("Accuracy was 78 percent on the dev split.") },
    { name: "metrics-b.txt", mimeType: "text/plain", buffer: Buffer.from("Accuracy was 87 percent on the test split.") },
  ]);
  await find(".project-entry").nth(4).waitFor();
  for (const index of [0, 1, 2]) await find(".project-entry input").nth(index).uncheck();
  await ask("对比两篇的 accuracy、数据集和实验结果，并给出研究方向");
  const updated = find(".research-plan").last();
  await updated.locator("summary").click();
  await updated.locator(".plan-gaps").waitFor();
  assert.equal(await updated.locator("[data-tool=supplement_search].succeeded").count(), 2);
  assert.equal(await updated.locator("[data-tool=extract_experiment]").count(), 0);
  assert.equal(await updated.locator("[data-tool=analyze_document].succeeded").count(), 2);
  assert.equal(await updated.locator(".run-step.waiting").count(), 0);
  assert.match(await updated.innerText(), /划分不同/);
  await updated.scrollIntoViewIfNeeded();
  assert.ok(await updated.locator("progress").evaluate(el => el.value === el.max));
  // Let the progress fill transition settle in the documentation screenshot.
  if (process.env.WEB_TEST_OUTPUT) await page.waitForTimeout(230);
  await capture("research-supplement");
  await page.setViewportSize({width:390,height:844});
  await updated.scrollIntoViewIfNeeded();
  assert.ok(await updated.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await capture("research-mobile");
  await page.setViewportSize({width:1500,height:900});
  console.log("PASS adaptive plan, supplementary searches, splits, evidence gaps and mobile progress");
  assert.match(await find("article.assistant .answer-text").innerText(), /D1 报告 78%.*D2 报告 87%/s);
  await find(".session-select").selectOption(session);
  await find(".comparison-table").nth(2).waitFor();
  assert.equal(await find(".project-entry input:checked").count(), 3);
  await checkMemories(page, capture);
  if (process.env.WEB_TEST_RECOVERY) await checkRecovery(page, capture);
  await find("#research-project").selectOption("");
  await find(".project-scope").waitFor({state:"detached"});
  if (process.env.WEB_TEST_RECOVERY) await checkCursorReconnect(page);
  await find(".lang-switch").click();
  console.log("PASS project selection, source switches, follow-ups, history restore, mobile citation");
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
  const remember = find(".privacy-banner input");
  const stored = () => page.evaluate(() => localStorage.getItem("qaagent.llmConfig.v1"));
  await provider.selectOption("custom_openai");
  await find(".settings-body select").last().selectOption("__custom_model__");
  const model = page.getByLabel("Model ID", { exact: true });
  const endpoint = page.getByLabel("Base URL", { exact: true });
  await model.fill("demo-custom");
  await endpoint.fill("https://example.invalid/v1");
  await key.fill("custom-placeholder");
  assert.ok(!(await stored()).includes("custom-placeholder"));
  await remember.check();
  await page.reload({ waitUntil: "networkidle" });
  assert.match(await find(".model-button").innerText(), /custom_openai\/demo-custom/);
  await open();
  assert.equal(await model.inputValue(), "demo-custom");
  assert.equal(await endpoint.inputValue(), "https://example.invalid/v1");
  assert.equal(await key.getAttribute("type"), "password");
  assert.equal(await key.inputValue(), "custom-placeholder");
  assert.ok(await remember.isChecked());
  await remember.uncheck();
  assert.ok(!(await stored()).includes("custom-placeholder"));
  await page.reload({ waitUntil: "networkidle" });
  await open();
  assert.equal(await model.inputValue(), "demo-custom");
  assert.equal(await key.inputValue(), "");
  await remember.check();
  await key.fill("custom-placeholder");
  await provider.selectOption("openai");
  assert.equal(await key.inputValue(), "");
  assert.ok(!await remember.isChecked());
  assert.ok(!(await stored()).includes("custom-placeholder"));
  console.log("PASS custom model reload, opt-in key persistence, removal and provider isolation");
  await key.fill("demo-placeholder");
  assert.ok(!(await stored()).includes("demo-placeholder"));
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
  await remember.check();
  await find(".settings-actions .secondary-button").click();
  assert.equal(await stored(), null);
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
    await page.goto(process.env.WEB_TEST_URL || "http://127.0.0.1:3000", { waitUntil: "networkidle" });
    await checkWorkspace(page, capture);
    await checkProjects(page, capture);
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

async function checkMemories(page, capture) {
  const panel = page.locator("dialog.memory-panel");
  const button = (name, root = panel) => root.getByRole("button", { name, exact: true });
  const memory = text => panel.locator("section").filter({hasText:text}).first();
  const open = () => page.locator(".memory-open").click();
  const close = async () => {
    await panel.locator(".memory-close").click();
    await panel.waitFor({state:"detached"});
  };
  const ask = async (question, expected) => {
    await page.locator(".new-chat-btn").click();
    await page.locator(".composer-input").fill(question);
    await page.locator(".send-button").click();
    await page.locator("article.assistant .answer-text").filter({hasText:expected}).waitFor();
    await page.locator(".memory-open:enabled").waitFor();
  };
  await page.locator(".memory-note").first().click();
  await panel.locator("textarea").fill("核对数据集拆分后再比较精度");
  await button("保存").click();
  await memory("核对数据集拆分").getByText(/\d+ 条引用/).waitFor();
  await close();
  await ask("我的研究方向是稀疏融合。", "待确认 1");
  await page.locator(".memory-summary").click();
  await button("确认使用",memory("稀疏融合")).click();
  await memory("稀疏融合").getByText("已生效").waitFor();
  await memory("metrics-a").locator(".memory-source button").first().click();
  await panel.locator(".memory-source div button").first().waitFor();
  await capture("memory-panel");
  const link = panel.locator(".inline-citation-btn").first();
  const target = await link.getAttribute("data-source");
  assert.ok(target);
  await link.click();
  await panel.waitFor({state:"detached"});
  await page.waitForFunction(id => document.querySelector(".reader-preview-bar select").value === id, target);
  await page.locator(".struct-line-row.highlighted").first().waitFor();
  await ask("我的研究方向是什么？", "稀疏融合");
  await open();
  await button("修改",memory("稀疏融合")).click();
  await panel.locator("textarea").fill("多模态学习");
  await button("保存").click();
  await memory("多模态学习").waitFor();
  await button("个人 · 跨项目").click();
  await panel.getByText(/暂无记忆/).waitFor();
  await button("新增记忆").click();
  await panel.locator("textarea").fill("优先使用 PyTorch");
  await button("保存").click();
  await memory("PyTorch").waitFor();
  await page.setViewportSize({width:390,height:844});
  assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await capture("memory-mobile");
  await page.setViewportSize({width:1500,height:900});
  await close();
  await ask("我的技术偏好是什么？", "PyTorch");
  await ask("我的研究方向是什么？", "多模态学习");
  await open();
  await button("删除",memory("多模态学习")).click();
  await button("确认删除").click();
  await memory("多模态学习").waitFor({state:"detached"});
  await panel.locator("input[type=checkbox]").uncheck();
  await close();
  await ask("我的技术偏好是什么？", "长期记忆已关闭");
  await open();
  await panel.locator("input[type=checkbox]").check();
  await close();
  await ask("我的研究方向是什么？", "没有符合条件");
  console.log("PASS scoped memory, source, confirmation, new chats, personal preferences, edits, deletion, opt-out");
}

// With scripts/recovery_fixture.py, delay only the final verification of a real run.
async function checkRecovery(page, capture) {
  const find = selector => page.locator(selector);
  const submissions = [];
  const subscriptions = [];
  const track = request => {
    const url = new URL(request.url());
    if (url.pathname.endsWith("/chat/stream")) submissions.push(url);
    if (url.pathname.endsWith("/events")) subscriptions.push(url.pathname);
  };
  page.on("request", track);
  const start = async () => {
    await find(".new-chat-btn:enabled").click();
    await find(".composer-input").fill("对比论文的 retrieval precision 和实验结果 checkpointprobe");
    await find(".send-button").click();
    await find(".run-step.running[data-tool=verify_citations]").waitFor();
  };
  await start();
  await page.reload({ waitUntil: "domcontentloaded" });
  await find(".run-step.running[data-tool=verify_citations]").waitFor();
  const original = await find(".session-select").inputValue();
  assert.ok(original);
  await find(".run-toggle").click();
  await find(".run-recovery").filter({hasText:"已暂停"}).waitFor();
  await page.reload({ waitUntil: "domcontentloaded" });
  await find(".run-recovery").filter({hasText:"已暂停"}).waitFor();
  assert.equal(await find(".session-select").inputValue(), original);
  assert.equal(await find(".run-step.running").count(), 0);
  await page.setViewportSize({width:390,height:844});
  assert.ok(await find(".agent-composer").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await capture("research-paused");
  await find(".run-toggle:enabled").click();
  await find(".composer-input:enabled").waitFor();
  await find(".comparison-table").waitFor();
  assert.match(await find(".run-recovery").innerText(), /复用 [1-9]/);
  assert.equal(await find("article.user").count(), 1);
  assert.equal(await find("article.assistant").count(), 1);
  assert.equal(submissions.length, 1);
  assert.equal(subscriptions.length, 3);
  assert.equal(new Set(subscriptions).size, 1);
  await page.setViewportSize({width:1500,height:900});
  await capture("research-recovered");
  await start();
  await find(".agent-composer .danger-button").click();
  await find(".composer-input:enabled").waitFor();
  await page.reload({waitUntil:"networkidle"});
  await find("article.assistant .answer-text").waitFor();
  assert.equal(await find(".run-toggle").count(), 0);
  assert.equal(await find(".comparison-table").count(), 0);
  page.off("request",track);
  console.log("PASS live and paused reload, checkpoint resume, single submission, explicit cancellation");
}

async function checkCursorReconnect(page) {
  const find = selector => page.locator(selector);
  await find(".agent-composer input[type=file]").setInputFiles({
    name: "resume-probe.txt", mimeType: "text/plain", buffer: Buffer.from("The retrieval precision was 86 percent.")
  });
  await find(".starter-chip").first().waitFor();
  // Drop a real POST stream after the first committed frame. No fabricated events.
  await page.evaluate(() => {
    const original = window.fetch;
    window.fetch = async (...args) => {
      if (!String(args[0]).includes("/chat/stream")) return original(...args);
      window.fetch = original;
      const response = await original(...args);
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (!buffer.includes("\n\n")) {
        const {value, done} = await reader.read();
        if (done) throw new Error("Missing first event");
        buffer += decoder.decode(value, {stream:true});
      }
      await reader.cancel();
      return new Response(buffer.slice(0,buffer.indexOf("\n\n")+2), {headers:response.headers});
    };
  });
  const cursor = page.waitForRequest(request => {
    const url = new URL(request.url());
    return url.pathname.endsWith("/events") && url.searchParams.get("after") === "1";
  });
  await find(".composer-input").fill("What was the retrieval precision?");
  await find(".send-button").click();
  const request = await cursor;
  const session = new URL(request.url()).searchParams.get("session_id");
  await find(".composer-input:enabled").waitFor();
  await find("article.assistant").filter({hasText:"86 percent"}).waitFor();
  await page.reload({waitUntil:"networkidle"});
  assert.equal(await find(".session-select").inputValue(), session);
  assert.equal(await find("article.user").count(), 1);
  assert.equal(await find("article.assistant").count(), 1);
  console.log("PASS automatic cursor reconnect after disconnect and single-document session reload");
}
