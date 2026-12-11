import { test, expect, type Page } from "@playwright/test";

/**
 * Имитация клиента Telegram: SDK подменяется заглушкой с событиями.
 * Это проверка контракта с SDK, а не проверка в настоящем Telegram.
 */
const STUB = `(() => {
  const handlers = {}, back = [];
  const calls = (window.__tg = { header: [], background: [], back: [], swipes: 0 });
  const app = {
    initData: "",
    version: "8.0",
    colorScheme: "dark",
    viewportHeight: 700,
    safeAreaInset: { top: 47, bottom: 34, left: 0, right: 0 },
    contentSafeAreaInset: { top: 46, bottom: 0, left: 0, right: 0 },
    isVersionAtLeast: (v) => Number(v.split(".")[0]) <= 8,
    ready() {}, expand() {},
    disableVerticalSwipes() { calls.swipes++; },
    setHeaderColor(c) { calls.header.push(c); },
    setBackgroundColor(c) { calls.background.push(c); },
    onEvent(e, f) { (handlers[e] ||= []).push(f); },
    offEvent(e, f) { handlers[e] = (handlers[e] || []).filter((x) => x !== f); },
    BackButton: {
      show() { calls.back.push("show"); }, hide() { calls.back.push("hide"); },
      onClick(f) { back.push(f); }, offClick(f) { back.splice(back.indexOf(f) >>> 0, 1); },
    },
    HapticFeedback: { selectionChanged() {}, notificationOccurred() {} },
  };
  window.__emit = (e) => (handlers[e] || []).forEach((f) => f());
  window.__back = () => back.at(-1)?.();
  window.Telegram = { WebApp: app };
})();`;

const telegram = (page: Page) =>
  page.route("https://telegram.org/**", (route) =>
    route.fulfill({ contentType: "text/javascript", body: STUB }),
  );
const css = (page: Page, name: string) =>
  page.evaluate(
    (n) => document.documentElement.style.getPropertyValue(n),
    name,
  );

test.beforeAll(async ({ request }) => {
  const marker = await request.get("/api/v1/visual-fixture");
  expect(await marker.text()).toBe("interview-stage8-isolated");
});
test.beforeEach(({ page }) => telegram(page));

test("Ссылка запуска открывает урок, нативная «Назад» возвращает на главную", async ({
  page,
}) => {
  await page.goto("/?dev_account=801&startapp=lesson_py-types");
  await expect(page).toHaveURL(/\/theory\/lesson\/py-types$/);
  await expect(page.locator(".concept").first()).toBeVisible();
  expect(await page.evaluate(() => window.__tg.back.at(-1))).toBe("show");
  expect(await page.evaluate(() => window.__tg.swipes)).toBe(1);
  await page.evaluate(() => window.__back());
  await expect(page).toHaveURL(/\/$/);
  await expect(page.locator(".learn-hero")).toBeVisible();
  expect(await page.evaluate(() => window.__tg.back.at(-1))).toBe("hide");
});

test("Неизвестный параметр запуска оставляет главную", async ({ page }) => {
  await page.goto("/?dev_account=801&startapp=lesson_..%2Fadmin");
  await expect(page.locator(".learn-hero")).toBeVisible();
  await expect(page).toHaveURL(/127\.0\.0\.1:5173\/\?/);
});

test("Тема, цвет шапки, safe area и высота окна следуют за Telegram", async ({
  page,
}) => {
  await page.goto("/?dev_account=801");
  await expect(page.locator(".learn-hero")).toBeVisible();
  const root = page.locator("html");
  await expect(root).toHaveAttribute("data-appearance", "dark");
  expect(await page.evaluate(() => window.__tg.header.at(-1))).toBe("#000000");
  expect(await css(page, "--tg-safe-area-inset-top")).toBe("47px");
  expect(await css(page, "--tg-content-safe-area-inset-top")).toBe("46px");
  expect(await css(page, "--app-height")).toBe("700px");
  await page.evaluate(() => {
    const app = window.Telegram!.WebApp!;
    app.colorScheme = "light";
    app.viewportHeight = 520;
    window.__emit("themeChanged");
    window.__emit("viewportChanged");
  });
  await expect(root).toHaveAttribute("data-appearance", "light");
  expect(await page.evaluate(() => window.__tg.header.at(-1))).toBe("#F5F5F7");
  expect(await page.evaluate(() => window.__tg.background.at(-1))).toBe(
    "#F5F5F7",
  );
  expect(await css(page, "--app-height")).toBe("520px");
  // Отступ шапки учитывает вырез устройства.
  const top = await page
    .locator("header#top")
    .evaluate((e) => e.getBoundingClientRect().height);
  expect(top).toBeGreaterThan(46);
  for (const width of [320, 375, 390, 430]) {
    await page.setViewportSize({ width, height: 700 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  }
});

declare global {
  interface Window {
    __tg: {
      header: string[];
      background: string[];
      back: string[];
      swipes: number;
    };
    __emit: (event: string) => void;
    __back: () => void;
  }
}
