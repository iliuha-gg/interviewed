import { test, expect } from "@playwright/test";
import {
  apiCalls,
  devToken,
  offlineTelegram,
  serveBuilt,
  SESSION,
} from "./support";

test.beforeAll(async ({ request }) => {
  const marker = await request.get("/api/v1/visual-fixture");
  expect(await marker.text()).toBe("interview-stage8-isolated");
});
test.beforeEach(({ page }) => offlineTelegram(page));

const greeting = /Привет/;

test("Вход, восстановление после перезагрузки и число запросов главной", async ({
  page,
}) => {
  const calls = apiCalls(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: greeting })).toBeVisible();
  await page.waitForLoadState("networkidle");
  const first = [...calls];
  console.log("Запросы первой загрузки:", first.join(", "));
  expect(first.filter((c) => c.includes("/auth/"))).toHaveLength(1);
  expect(new Set(first).size).toBe(first.length);
  calls.length = 0;
  await page.reload();
  await expect(page.getByRole("heading", { name: greeting })).toBeVisible();
  await page.waitForLoadState("networkidle");
  console.log("Запросы после перезагрузки:", calls.join(", "));
  expect(calls.filter((c) => c.includes("/auth/"))).toHaveLength(0);
  expect(new Set(calls).size).toBe(calls.length);
});

test("Недействительная сессия заменяется одним повторным входом", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: greeting })).toBeVisible();
  await page.evaluate((k) => sessionStorage.setItem(k, "expired"), SESSION);
  const calls = apiCalls(page);
  await page.reload();
  await expect(page.getByRole("heading", { name: greeting })).toBeVisible();
  expect(calls.filter((c) => c.includes("/auth/"))).toHaveLength(1);
  expect(calls.filter((c) => c === "GET /api/v1/dashboard")).toHaveLength(2);
});

test("Production-сборка вне Telegram не входит и не знает dev-входа", async ({
  page,
}) => {
  const calls = apiCalls(page);
  await serveBuilt(page);
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Откройте приложение в Telegram" }),
  ).toBeVisible();
  for (const width of [320, 390, 430, 1080]) {
    await page.setViewportSize({ width, height: 844 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  }
  expect(calls).toEqual([]);
});

test("Production-сборка отправляет исходный initData и не повторяет его", async ({
  page,
  request,
}) => {
  const raw =
    "query_id=AAE&user=%7B%22id%22%3A801%7D&auth_date=1700000000&hash=" +
    "a".repeat(64);
  await page.addInitScript((initData) => {
    window.Telegram = {
      WebApp: {
        initData,
        // Небезопасная копия не должна участвовать в авторизации.
        initDataUnsafe: { user: { id: 999 } },
      } as never,
    };
  }, raw);
  const token = await devToken(request);
  const bodies: unknown[] = [];
  await serveBuilt(page);
  await page.route("**/api/v1/auth/telegram", async (route) => {
    bodies.push(route.request().postDataJSON());
    await route.fulfill({
      json: { access_token: token, token_type: "bearer" },
    });
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: greeting })).toBeVisible();
  expect(bodies).toEqual([{ initData: raw }]);
  await page.reload();
  await expect(page.getByRole("heading", { name: greeting })).toBeVisible();
  expect(bodies).toHaveLength(1);
  // Срок сессии истёк, а подписанная строка уже использована.
  await page.evaluate((k) => sessionStorage.setItem(k, "expired"), SESSION);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Сессия завершилась" }),
  ).toBeVisible();
  expect(bodies).toHaveLength(1);
});

test("Отказ сервера во входе показывает понятные состояния", async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.Telegram = { WebApp: { initData: "auth_date=1&hash=b" } as never };
  });
  await serveBuilt(page);
  let reply = 503;
  await page.route("**/api/v1/auth/telegram", (route) =>
    route.fulfill({ status: reply, json: { detail: "x" } }),
  );
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Не удалось войти" }),
  ).toBeVisible();
  reply = 401;
  await page.getByRole("button", { name: "Повторить" }).click();
  await expect(
    page.getByRole("heading", { name: "Сессия завершилась" }),
  ).toBeVisible();
});

test("Два учащихся видят только свои данные", async ({ browser, request }) => {
  const owner = await devToken(request, 801);
  const history = await request.get("/api/v1/statistics/attempts?limit=1", {
    headers: { Authorization: "Bearer " + owner },
  });
  const [attempt] = await history.json();
  expect(attempt?.id).toBeTruthy();
  const other = await browser.newContext({
    baseURL: "http://127.0.0.1:5173",
    viewport: { width: 390, height: 844 },
  });
  const page = await other.newPage();
  await offlineTelegram(page);
  await page.goto("/?dev_account=802");
  await expect(page.getByRole("heading", { name: greeting })).toBeVisible();
  await page.goto("/tests/results/" + attempt.id);
  await expect(page.getByText("Материал недоступен.")).toBeVisible();
  const own = await page.evaluate(async (k) => {
    const r = await fetch("/api/v1/statistics/attempts", {
      headers: { Authorization: "Bearer " + sessionStorage.getItem(k) },
    });
    return r.json();
  }, SESSION);
  expect(own).toEqual([]);
  await other.close();
});

test("Прогресс урока сохраняется на сервере и виден в новой вкладке", async ({
  page,
  context,
}) => {
  await page.goto("/theory/lesson/py-collections");
  const select = page.getByLabel("Раздел урока");
  await expect(select).toBeEnabled();
  await select.selectOption("1");
  await expect(select).toHaveValue("1");
  await page.waitForLoadState("networkidle");
  const fresh = await context.newPage();
  await offlineTelegram(fresh);
  await fresh.goto("/theory/lesson/py-collections");
  await expect(fresh.getByLabel("Раздел урока")).toHaveValue("1");
});

test("Статистика обновляется после завершённой тренировки без перезагрузки", async ({
  page,
}) => {
  await page.goto("/stats");
  await expect(
    page.getByRole("heading", { name: "Динамика точности" }),
  ).toBeVisible();
  await page.waitForLoadState("networkidle");
  const before = await page.locator("main").innerText();
  await page.goto("/tests/config?mode=practice");
  await page.getByLabel("Своё количество").fill("1");
  await page.getByRole("button", { name: "Начать тест" }).click();
  await page.locator(".option").first().click();
  await page.getByRole("button", { name: "Подтвердить ответ" }).click();
  await expect(
    page.getByRole("heading", { name: "Разбор ответа" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Завершить", exact: true }).click();
  await page.getByRole("button", { name: "Сдать тест" }).click();
  await expect(
    page.getByRole("heading", { name: "Итоговый балл" }),
  ).toBeVisible();
  // Экран результатов скрывает панель вкладок: переход внутри SPA, без перезагрузки.
  await page.evaluate(() => {
    history.pushState(history.state, "", "/stats");
    dispatchEvent(new PopStateEvent("popstate", { state: history.state }));
  });
  await expect(
    page.getByRole("heading", { name: "Динамика точности" }),
  ).toBeVisible();
  await expect.poll(() => page.locator("main").innerText()).not.toBe(before);
});
