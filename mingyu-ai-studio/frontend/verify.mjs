import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
const { html, steps } = JSON.parse(readFileSync(0, "utf8"));
const browser = await chromium.launch({
  executablePath: process.env.STUDIO_CHROME || "/usr/bin/google-chrome",
  chromiumSandbox: true,
});
const logs = [],
  shots = [];
let ok = true;
try {
  for (const width of [1280, 390]) {
    const ctx = await browser.newContext({
      viewport: { width, height: 800 },
      offline: true,
      serviceWorkers: "block",
      acceptDownloads: false,
    });
    await ctx.route("**/*", (route) => route.abort());
    const page = await ctx.newPage();
    page.setDefaultTimeout(1700);
    const errors = new Set(),
      actions = [];
    function error(msg) {
      if (errors.size < 5) errors.add(String(msg).slice(0, 240));
    }
    page.on("pageerror", (e) => error(e.message));
    page.on("console", (m) => {
      if (m.type() === "error") error(m.text());
    });
    try {
      await page.route("https://studio.invalid/", (r) =>
        r.fulfill({
          contentType: "text/html",
          body: '<style>*{margin:0;border:0}iframe{width:100vw;height:100vh}</style><iframe sandbox="allow-scripts"></iframe>',
        }),
      );
      await page.goto("https://studio.invalid/");
      await page.evaluate((src) => {
        window.errors = [];
        window.onmessage = (e) => {
          if (e.data?.studioError && errors.length < 5)
            errors.push(String(e.data.studioError).slice(0, 240));
        };
        document.querySelector("iframe").srcdoc = src;
      }, html);
      const frame = page.frameLocator("iframe");
      await frame.locator("body").waitFor({ state: "attached" });
      await page.waitForTimeout(300);
      const body = frame.locator("body");
      async function layout() {
        if (
          await body.evaluate(
            (b) => b.ownerDocument.documentElement.scrollWidth > innerWidth + 2,
          )
        )
          error("가로 넘침");
      }
      await layout();
      if (
        !(await body.evaluate(
          (b) =>
            !!b.innerText.trim() ||
            !!b.querySelector("input,textarea,svg,canvas,img,video,select"),
        ))
      )
        error("빈 화면");
      if (steps.length) {
        for (const [i, step] of steps.entries()) {
          const { action, selector, value } = step;
          if (selector.includes(">>"))
            throw Error("CSS 선택자만 사용할 수 있습니다");
          const el = frame.locator("css=" + selector);
          try {
            if (action === "fill") await el.fill(value);
            else if (action === "click") await el.click();
            else if (action === "absent") await el.waitFor({ state: "hidden" });
            else if (action === "contains") {
              await el
                .filter({ hasText: value })
                .first()
                .waitFor({ state: "visible" });
            } else throw Error("미지원 동작");
            actions.push(i + 1 + " " + action + " " + selector);
          } catch (e) {
            throw Error(
              i +
                1 +
                "단계 실패 · " +
                action +
                " " +
                selector +
                " " +
                (action === "contains" ? value : "") +
                " " +
                e.message,
            );
          }
        }
      } else {
        actions.push("기본 검사");
        const input = frame
          .locator(
            "input:is(:not([type]),[type=text],[type=search],[type=email],[type=number]):enabled:visible:not([readonly]),textarea:enabled:visible:not([readonly])",
          )
          .first();
        if (await input.count()) {
          const type = await input.getAttribute("type");
          await input.fill(
            type === "number"
              ? "3"
              : type === "email"
                ? "test@example.org"
                : "테스트",
          );
          actions.push("입력");
        }
        const button = frame
          .locator(
            "button:enabled:visible,input[type=submit]:enabled:visible,[role=button]:visible:not([aria-disabled=true])",
          )
          .first();
        if (await button.count()) {
          await button.click();
          actions.push("클릭");
        }
      }
      await page.waitForTimeout(250);
      await layout();
    } catch (e) {
      error(e.message);
    }
    for (const e of await page.evaluate(() => window.errors || [])) error(e);
    logs.push(
      width +
        "px · " +
        [
          "로드",
          ...actions,
          errors.size ? [...errors].join(" / ") : "통과",
        ].join(" · "),
    );
    if (errors.size) {
      ok = false;
      shots.push({
        width,
        image: (
          await page.screenshot({ type: "jpeg", quality: 45, timeout: 2000 })
        ).toString("base64"),
      });
    }
    await ctx.close();
  }
  console.log(
    JSON.stringify({ kind: "Playwright", ok, log: logs.join("\n"), shots }),
  );
} finally {
  await browser.close();
}
