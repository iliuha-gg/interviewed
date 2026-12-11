import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";
const base = "http://127.0.0.1:5173";
const browser = await chromium.launch();
try {
  const ctx = await browser.newContext({
    baseURL: base,
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 1,
    locale: "ru-RU",
  });
  const page = await ctx.newPage();
  const marker=await ctx.request.get(base+"/api/v1/visual-fixture");
  if(await marker.text()!=="interview-stage8-isolated")throw Error("Требуется изолированный стенд");
  // Тот же локальный аккаунт 801, что и у страницы в режиме разработки.
  const login = await ctx.request.post(base + "/api/v1/auth/dev/login", {
    data: { account: 801 },
  });
  const headers = {
    Authorization: "Bearer " + (await login.json()).access_token,
  };
  const get = async (path) =>
    (await ctx.request.get(base + "/api/v1" + path, { headers })).json();
  const dashboard = await get("/dashboard");
  const completed = (
    await get("/statistics/attempts?status=completed&limit=1")
  )[0];
  const lesson = dashboard.continue_at;
  const response = await ctx.request.post(base + "/api/v1/quiz/attempts", {
    data: { request_key: crypto.randomUUID(), mode: "practice", count: 2 },
    headers,
  });
  const attempt = await response.json();
  if (!attempt.id) throw Error("Не удалось подготовить попытку");
  for (const theme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    // Тестовый SDK стенда сообщает светлую colorScheme: тему задаём настройкой.
    await page.goto("/");
    await page.evaluate(
      (t) =>
        localStorage.setItem(
          "interview-appearance",
          JSON.stringify({ theme: t, motion: false, haptics: true }),
        ),
      theme,
    );
    const dir = "screenshots/" + theme;
    await mkdir(dir, { recursive: true });
    for (const [name, path, ready] of [
      ["home", "/", ".learn-hero"],
      ["theory", "/theory", ".subjectgrid .row"],
      ["subject", "/theory/subject/" + lesson.subject_id, ".rows a"],
      ["chapter", "/theory/chapter/" + lesson.chapter_id, ".rows a"],
      ["lesson", "/theory/lesson/" + lesson.lesson_id, ".concept pre"],
      ["tests", "/tests", ".exam-hero"],
      ["config", "/tests/config", ".mode"],
      ["quiz", "/tests/attempt/" + attempt.id, ".option"],
      ["results", "/tests/results/" + completed.id, ".result-grid"],
      ["review", "/tests/review/" + completed.id, ".explanation"],
      ["stats", "/stats", ".chartbox svg"],
      ["mistakes", "/mistakes", ".rows .row"],
      ["profile", "/profile", ".switch-row"],
    ]) {
      await page.goto(path);
      await page.locator(ready).first().waitFor();
      await page.waitForTimeout(280);
      if (
        await page.evaluate(
          () => document.documentElement.scrollWidth > innerWidth,
        )
      )
        throw Error("Переполнение " + name);
      for(const width of [320,375,390,430,1080]){
        await page.setViewportSize({width,height:844});
        if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))
          throw Error("Переполнение "+name+" при ширине "+width);
      }
      await page.setViewportSize({width:390,height:844});
      await page.waitForTimeout(80);
      await page.screenshot({ path: dir + "/" + name + ".png" });
    }
  }
  await page.goto("/tests/attempt/" + attempt.id);
  await page.locator(".option").first().click();
  await page.getByRole("button", { name: "Подтвердить ответ" }).click();
  await page.locator(".explanation").waitFor();
  for (const theme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme: theme });
    await page.screenshot({ path: "screenshots/" + theme + "/feedback.png" });
  }
  await page.emulateMedia({ colorScheme: "light" });
  await page.setViewportSize({ width: 1080, height: 840 });
  await page.goto("/");
  await page.locator(".learn-hero").waitFor();
  await page.waitForTimeout(250);
  await page.screenshot({ path: "screenshots/desktop.png" });
  await ctx.close();
  const demo = await browser.newContext({
    viewport: { width: 390, height: 844 },
    recordVideo: {
      dir: "test-results/video",
      size: { width: 390, height: 844 },
    },
  });
  const p = await demo.newPage();
  await p.goto(base);
  await p.locator(".learn-hero").waitFor();
  const r = await p.locator(".glass-track").boundingBox();
  const y = r.y + r.height / 2;
  await p.mouse.move(r.x + r.width / 8, y);
  await p.mouse.down();
  for (let i = 0; i <= 30; i++) {
    await p.mouse.move(r.x + (r.width * (1 + (6 * i) / 30)) / 8, y);
    await p.waitForTimeout(22);
  }
  await p.mouse.up();
  await p.waitForTimeout(500);
  const video = p.video();
  await demo.close();
  await video.saveAs("screenshots/navigation.webm");
} finally {
  await browser.close();
}
