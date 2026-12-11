import { test, expect } from "@playwright/test";
import { enter, OWNER, MODERATOR } from "./control-support";

/** Платформа: рассылки (без запуска отправителя), функции, система, аудит, настройки. */
const fresh = () => 7100000000 + Math.floor(Math.random() * 800000000);

test("Владелец: разделы платформы, рассылка-черновик и отмена", async ({
  page,
}) => {
  await enter(page, OWNER, "/control");
  for (const name of [
    /Рассылки/,
    /Функции/,
    /Состояние системы/,
    /Журнал аудита/,
    /Настройки/,
  ])
    await expect(page.getByRole("link", { name })).toBeVisible();
  await page.getByRole("link", { name: /Рассылки/ }).click();
  const text = "E2E черновик " + Date.now();
  await page.getByLabel(/^Текст/).fill(text);
  await page.getByRole("radio", { name: "Все" }).click();
  await page.getByRole("button", { name: "Посчитать получателей" }).click();
  await expect(
    page.getByRole("button", { name: /Получателей: \d+/ }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Сохранить черновик" }).click();
  const card = page.locator(".c-broadcast").filter({ hasText: text });
  await expect(card).toContainText("Черновик");
  await card.getByRole("button", { name: "Отменить" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить" })
    .click();
  await expect(card).toContainText("Отменена");
  await page.goto("/control/audit");
  await expect(
    page.getByText(/broadcast\.cancel|broadcast\.create/).first(),
  ).toBeVisible();
});

test("Состояние системы без секретов", async ({ page }) => {
  await enter(page, OWNER, "/control/system");
  await expect(
    page.getByRole("heading", { name: "Состояние системы" }),
  ).toBeVisible();
  await expect(page.getByText("Задержка запроса")).toBeVisible();
  await expect(page.locator("body")).not.toContainText("preview-stand-token");
});

test("Флаг кнопки «Сообщить» скрывает её у учащихся", async ({
  page,
  browser,
}) => {
  await enter(page, OWNER, "/control/features");
  const toggle = page.getByRole("switch", {
    name: "Кнопка «Сообщить об ошибке»",
  });
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  try {
    const user = await browser.newPage();
    await enter(user, fresh());
    await user.goto("/theory/lesson/py-types");
    await expect(user.getByRole("button", { name: "Далее" })).toBeVisible();
    await expect(
      user.getByRole("button", { name: "Сообщить об ошибке" }),
    ).toHaveCount(0);
  } finally {
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-checked", "true");
  }
});

test("Модератор не видит разделов платформы и настроек", async ({ page }) => {
  await enter(page, MODERATOR, "/control");
  await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();
  for (const name of [
    /Рассылки/,
    /Состояние системы/,
    /Журнал аудита/,
    /Настройки/,
  ])
    await expect(page.getByRole("link", { name })).toHaveCount(0);
  await page.goto("/control/settings");
  await expect(page).toHaveURL(/\/control$/);
});
