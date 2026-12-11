import { test, expect } from "@playwright/test";
import { devToken, offlineTelegram, serveBuilt, SESSION } from "./support";
test.beforeEach(({ page }) => offlineTelegram(page));
test.beforeAll(async ({request})=>{
 const marker=await request.get("/api/v1/visual-fixture");
 expect(await marker.text()).toBe("interview-stage8-isolated");
});
test("Каталог, ширины и доступность панели", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Привет/ })).toBeVisible();
  const nav = page.getByRole("navigation");
  for (const w of [320, 375, 390, 430, 1080]) {
    await page.setViewportSize({ width: w, height: 844 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    const box = await nav
      .getByRole("link", { name: "Статистика" })
      .boundingBox();
    expect(box!.height).toBeGreaterThanOrEqual(44);
  }
  await nav.getByRole("link", { name: "Теория" }).click();
  await page
    .getByRole("textbox", { name: "Поиск по предметам" })
    .fill("несуществующий");
  await expect(
    page.getByText("Предметы по этому запросу не найдены."),
  ).toBeVisible();
  await page.getByRole("textbox").fill("Python");
  await page.getByRole("link", { name: /Python.*уроков/ }).click();
  await page.locator("main .rows a").first().click();
  await page.locator("main .rows a").first().click();
  await expect(page.getByLabel("Раздел урока")).toBeVisible();
  await expect(page.locator("pre").first()).toBeVisible();
  await page.getByRole("button", { name: "Ответ на собеседовании" }).click();
  await expect(
    page.getByRole("button", { name: "Ответ на собеседовании" }),
  ).toHaveAttribute("aria-expanded", "true");
});
test("Перетаскивание, отмена, клавиатура и быстрая смена вкладок", async ({
  page,
}) => {
  await page.goto("/");
  const nav = page.getByRole("navigation");
  const box = (await nav.boundingBox())!;
  const y = box.y + box.height / 2;
  const x = (i: number) => box.x + (box.width * (i + 0.5)) / 4;
  await page.mouse.move(x(0), y);
  await page.mouse.down();
  await page.mouse.move(x(3), y, { steps: 12 });
  await page.mouse.up();
  await expect(page).toHaveURL(/\/stats$/);
  await nav.getByRole("link", { name: "Статистика" }).focus();
  await page.keyboard.press("Home");
  await expect(page).toHaveURL(/\/$/);
  await page.mouse.move(x(0), y);
  await page.mouse.down();
  await page.mouse.move(x(1), y, { steps: 4 });
  await page
    .locator(".glass-track")
    .dispatchEvent("pointercancel", { pointerId: 1 });
  await page.mouse.up();
  await expect(page).toHaveURL(/\/$/);
  await page.mouse.move(x(0), y);
  await page.mouse.down();
  await page.mouse.move(x(0) + 1, y - 20, { steps: 3 });
  await page.mouse.up();
  await expect(page).toHaveURL(/\/$/);
  for (const name of ["Тесты", "Теория", "Статистика"])
    await nav.getByRole("link", { name }).click();
  await expect(
    page.getByRole("heading", { name: "Динамика точности" }),
  ).toBeVisible();
});
test("Экзамен, пропуск, восстановление и финальный разбор", async ({
  page,
}) => {
  await page.goto("/tests/config?mode=exam");
  await page.getByLabel("Своё количество").fill("2");
  await page.getByRole("button", { name: "Начать тест" }).click();
  await page.getByRole("button", { name: "Пропустить" }).click();
  await expect(
    page.getByRole("button", { name: /Вопрос 2 из 2/ }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Предыдущий" }).click();
  await page.locator(".option").first().click();
  await page.getByRole("button", { name: "Подтвердить ответ" }).click();
  await expect(page.getByText("Ответ сохранён")).toBeVisible();
  await expect(
    page.locator(".explanation,.option.correct,.option.incorrect"),
  ).toHaveCount(0);
  const first = await page.locator(".option[aria-pressed=true]").innerText();
  await page.reload();
  await expect(page.locator(".option[aria-pressed=true]")).toHaveText(first, {
    useInnerText: true,
  });
  await page.getByRole("button", { name: "Завершить", exact: true }).click();
  await page.getByRole("button", { name: "Сдать тест" }).click();
  await expect(
    page.getByRole("heading", { name: "Итоговый балл" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Посмотреть ответы" }).click();
  await expect(page.getByText("Правильный ответ")).toBeVisible();
});
test("Ошибки, тренировка, предпочтения и периоды", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/mistakes");
  await page.getByRole("button", { name: "Начать повторение" }).click();
  await page.locator(".option").first().click();
  await page.getByRole("button", { name: "Подтвердить ответ" }).click();
  await expect(
    page.getByRole("heading", { name: "Разбор ответа" }),
  ).toBeVisible();
  await page.goto("/profile");
  await page.getByRole("button", { name: "Тёмная" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "dark");
  await page.getByRole("switch", { name: "Анимации" }).uncheck();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-motion", "reduce");
  await page.goto("/stats");
  await page.getByRole("button", { name: "30 дней" }).click();
  await expect(page.locator(".cells span")).toHaveCount(30);
});
test("Загрузка, ошибка и восстановление", async ({ page }) => {
  let release!: () => void;
  const wait = new Promise<void>((r) => {
    release = r;
  });
  await page.route("**/api/v1/dashboard", async (route) => {
    await wait;
    await route.fulfill({ status: 503, body: "{}" });
  });
  await page.goto("/");
  await expect(
    page.getByRole("status", { name: "Загрузка", exact: true }),
  ).toBeVisible();
  release();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.unroute("**/api/v1/dashboard");
  await page.getByRole("button", { name: "Повторить" }).click();
  await expect(page.getByRole("heading", { name: /Привет/ })).toBeVisible();
});
test("Безопасные отступы, длинный текст, большие значения и офлайн", async ({
  page,
  context,
}) => {
  await page.addInitScript(() => {
    window.Telegram = {
      WebApp: {
        safeAreaInset: { top: 22, bottom: 18 },
        contentSafeAreaInset: { left: 8, right: 8 },
        viewportHeight: 740,
      },
    };
  });
  await page.route("**/api/v1/dashboard", async (route) => {
    const response = await route.fetch();
    const dto = await response.json();
    dto.profile.first_name = "Александра Александровна";
    dto.progress.completed_lessons = 123456;
    dto.progress.available_lessons = 234567;
    await route.fulfill({ response, json: dto });
  });
  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: /Привет, Александра/ }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  expect(
    await page
      .locator("#top")
      .evaluate((el) => getComputedStyle(el).paddingTop),
  ).toBe("22px");
  const nav = (await page.getByRole("navigation").boundingBox())!;
  expect(nav.y + nav.height).toBeLessThanOrEqual(740 - 18);
  await context.setOffline(true);
  await expect(
    page.getByText("Нет подключения к интернету", { exact: true }),
  ).toBeVisible();
  await context.setOffline(false);
});
test("Собранное приложение, возврат к уроку и сохранение концепта", async ({
  page,
  request,
}) => {
  // В production-сборке нет dev-входа: сессия восстанавливается из вкладки.
  const token = await devToken(request);
  await page.addInitScript(
    ([key, value]) => sessionStorage.setItem(key, value),
    [SESSION, token],
  );
  await serveBuilt(page);
  await page.goto("/theory/lesson/py-types");
  const select = page.getByLabel("Раздел урока");
  await expect(select).toBeEnabled();
  await select.selectOption("1");
  await expect(select).toHaveValue("1");
  await expect(select).toBeEnabled();
  await page.reload();
  await expect(select).toHaveValue("1");
  await page.getByRole("button", { name: "Технические детали" }).click();
  await expect(
    page.getByRole("button", { name: "Технические детали" }),
  ).toHaveAttribute("aria-expanded", "true");
  await page.goto("/stats");
  const period = page.getByRole("group", { name: "Период графика" });
  const b = (await period.boundingBox())!;
  await page.mouse.move(b.x + b.width / 8, b.y + b.height / 2);
  await page.mouse.down();
  await page.mouse.move(b.x + (b.width * 5) / 8, b.y + b.height / 2, {
    steps: 10,
  });
  await page.mouse.up();
  await expect(period.getByRole("button", { name: "90 дней" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator(".cells span")).toHaveCount(90);
});
