import { test, expect, type Page } from "@playwright/test";

/**
 * Gode Mode и Admin на изолированном стенде. Вход — настоящая подпись initData
 * тестовым токеном стенда (не реальный бот), SDK Telegram не загружается.
 * Это не проверка в клиенте Telegram.
 */
import { initData, enter, OWNER, MODERATOR } from "./control-support";
const fresh = () => 7100000000 + Math.floor(Math.random() * 800000000);
const tabs = (page: Page) => page.locator(".glass-track a");

test.beforeAll(async ({ request }) => {
  const marker = await request.get("/api/v1/visual-fixture");
  expect(await marker.text()).toBe("interview-stage8-isolated");
});

test("Обычный пользователь: четыре вкладки, раздел управления закрыт", async ({
  page,
}) => {
  await enter(page, fresh());
  await expect(tabs(page)).toHaveCount(4);
  await expect(page.locator(".wordmark").first()).toHaveText("interviewed.");
  await expect(page).toHaveTitle(/^interviewed\./);
  await page.goto("/control/admins");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("Раздел управления недоступен")).toBeVisible();
  await expect(tabs(page)).toHaveCount(4);
});

test("Владелец: Gode Mode, назначение, переключатели, ошибка и сохранение", async ({
  page,
}) => {
  await enter(page, OWNER);
  await expect(tabs(page)).toHaveCount(5);
  await expect(tabs(page).nth(4)).toHaveText("Gode Mode");
  await tabs(page).nth(4).click();
  await expect(page.getByRole("heading", { name: "Gode Mode" })).toBeVisible();
  await expect(page.getByText("Your platform. Your rules.")).toBeVisible();
  await page.getByRole("link", { name: /Администраторы/ }).click();
  await page.getByRole("button", { name: "Назначить" }).click();
  const id = fresh();
  await page.getByLabel("Telegram ID", { exact: true }).fill(String(id));
  await page.getByLabel("Набор прав").selectOption("moderator");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Назначить" })
    .click();
  await expect(page).toHaveURL(new RegExp("/control/admins/" + id + "$"));
  await expect(page.getByText("Ожидает входа")).toBeVisible();
  const exportSwitch = page.getByRole("switch", {
    name: "Экспорт пользователей",
  });
  await expect(exportSwitch).toHaveAttribute("aria-checked", "false");
  await exportSwitch.click();
  await expect(exportSwitch).toHaveAttribute("aria-checked", "true");
  await expect(page.locator(".c-bar")).toContainText("не сохранено");
  // Сбой сохранения не теряет черновик.
  await page.route("**/permissions", (r) =>
    r.fulfill({ status: 500, body: "{}" }),
  );
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText("Чувствительные права");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Сохранить" })
    .click();
  await expect(
    page.getByText("Черновик сохранён — можно повторить."),
  ).toBeVisible();
  await expect(exportSwitch).toHaveAttribute("aria-checked", "true");
  await page.unroute("**/permissions");
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Сохранить" })
    .click();
  await expect(page.locator(".c-bar")).toContainText("сохранено");
  await page.reload();
  await expect(
    page.getByRole("switch", { name: "Экспорт пользователей" }),
  ).toHaveAttribute("aria-checked", "true");
  // Клавиатура: пробел переключает, зависимые права снимаются вместе.
  const read = page.getByRole("switch", { name: "Просмотр пользователей" });
  await read.focus();
  await page.keyboard.press("Space");
  await expect(read).toHaveAttribute("aria-checked", "false");
  await expect(
    page.getByRole("switch", { name: "Экспорт пользователей" }),
  ).toHaveAttribute("aria-checked", "false");
});

test("Администратор: вкладка Admin, маршруты владельца закрыты", async ({
  page,
}) => {
  await enter(page, MODERATOR);
  await expect(tabs(page)).toHaveCount(5);
  await expect(tabs(page).nth(4)).toHaveText("Admin");
  await page.goto("/control/admins");
  await expect(page).toHaveURL(/\/control$/);
  await expect(page.getByText("Раздел недоступен")).toBeVisible();
  await expect(page.getByRole("link", { name: /Администраторы/ })).toHaveCount(
    0,
  );
  const res = await page.evaluate(async () => {
    const token = sessionStorage.getItem("interview.session");
    const r = await fetch("/api/v1/control/admins", {
      headers: { Authorization: "Bearer " + token },
    });
    return r.status;
  });
  expect(res).toBe(403);
});

for (const width of [320, 375, 390, 430, 768, 1080]) {
  test(`Пять вкладок помещаются: ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await enter(page, OWNER);
    await expect(tabs(page)).toHaveCount(5);
    const clipped = await tabs(page).evaluateAll(
      (links) => links.filter((a) => a.scrollWidth > a.clientWidth + 1).length,
    );
    expect(clipped).toBe(0);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  });
}

async function api(page: Page, path: string, method = "GET", body?: unknown) {
  return page.evaluate(
    async ([p, m, b]) => {
      const r = await fetch("/api/v1" + p, {
        method: m as string,
        headers: {
          Authorization:
            "Bearer " + sessionStorage.getItem("interview.session"),
          "Content-Type": "application/json",
        },
        body: b === undefined ? undefined : JSON.stringify(b),
      });
      return r.status;
    },
    [path, method, body] as const,
  );
}

test("Модератор видит только свои разделы", async ({ page }) => {
  await enter(page, MODERATOR, "/control");
  await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Пользователи/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Доступ/ })).toBeVisible();
  for (const hidden of [/Обзор/, /Администраторы/, /Приглашения/])
    await expect(page.getByRole("link", { name: hidden })).toHaveCount(0);
  await page.getByRole("link", { name: /Пользователи/ }).click();
  await expect(page.getByRole("button", { name: "CSV" })).toHaveCount(0);
  await page
    .getByRole("link", { name: /Доступ/ })
    .first()
    .isVisible();
});

test("Владелец: обзор с реальными данными и переключением периода", async ({
  page,
}) => {
  await enter(page, OWNER, "/control/dashboard");
  await expect(page.getByRole("heading", { name: "Обзор" })).toBeVisible();
  await expect(page.locator(".c-stat").first()).toContainText(/\d/);
  await page.getByRole("radio", { name: "30 дней" }).click();
  await expect(page.getByRole("radio", { name: "30 дней" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  await expect(page.getByText("Рост пользователей")).toBeVisible();
});

test("Режим по заявке: экран доступа, заявка, одобрение, возврат", async ({
  browser,
  page,
}) => {
  await enter(page, OWNER, "/control/access");
  await page.getByRole("radio", { name: /По заявке/ }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Сменить режим" })
    .click();
  await expect(page.getByRole("radio", { name: /По заявке/ })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  const learner = await browser.newPage();
  const id = fresh();
  try {
    await learner.route("https://telegram.org/**", (r) =>
      r.fulfill({ contentType: "text/javascript", body: "" }),
    );
    await learner.goto("/#tgWebAppData=" + encodeURIComponent(initData(id)));
    await expect(
      learner.getByRole("heading", { name: "Доступ по заявке" }),
    ).toBeVisible();
    await learner.getByRole("button", { name: "Отправить заявку" }).click();
    await expect(
      learner.getByRole("heading", { name: "Заявка на рассмотрении" }),
    ).toBeVisible();
    await page.goto("/control/users/" + id);
    await page.getByRole("button", { name: "Выдать доступ" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Подтвердить" })
      .click();
    await expect(page.getByText("Одобрен").first()).toBeVisible();
    await learner.getByRole("button", { name: "Проверить снова" }).click();
    await expect(learner.locator(".glass-nav")).toBeVisible();
  } finally {
    await learner.close();
    expect(
      await api(page, "/control/access/policy", "PUT", {
        access_mode: "public",
      }),
    ).toBe(200);
  }
});
