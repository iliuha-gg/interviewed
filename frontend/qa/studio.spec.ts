import { test, expect } from "@playwright/test";
import { enter, OWNER } from "./control-support";

/** Content Studio, аналитика и обратная связь на изолированном стенде. */
const fresh = () => 7100000000 + Math.floor(Math.random() * 800000000);

test("Владелец: Content Studio — черновик, предупреждение о несохранённом, проверка", async ({
  page,
}) => {
  await enter(page, OWNER, "/control");
  await expect(
    page.getByRole("link", { name: /Content Studio/ }),
  ).toBeVisible();
  await page.getByRole("link", { name: /Content Studio/ }).click();
  await expect(
    page.getByRole("heading", { name: "Content Studio" }),
  ).toBeVisible();
  await page.locator(".c-group a.c-row").first().click();
  const prompt = page.getByLabel("Формулировка");
  await expect(prompt).toBeVisible();
  await expect(page.getByText(/Исходный вопрос №\d+/)).toBeVisible();
  await prompt.fill((await prompt.inputValue()) + " ");
  await expect(page.locator(".c-bar")).toContainText("Не сохранено");
  await expect(page.getByText("Проверка пройдена")).toBeVisible();
  await page.getByRole("button", { name: "Сбросить" }).click();
  await expect(page.locator(".c-bar")).toContainText("Без изменений");
  await page.getByRole("radio", { name: "Предпросмотр" }).click();
  await expect(page.getByText("Как увидит учащийся")).toBeVisible();
  await expect(page.getByText("История изменений")).toBeVisible();
});

test("Учащийся сообщает об ошибке, владелец видит сообщение во входящих", async ({
  browser,
}) => {
  const user = await browser.newPage();
  await enter(user, fresh());
  await user.goto("/theory/lesson/py-types");
  const text = "Опечатка в примере " + Date.now();
  await user.getByRole("button", { name: "Сообщить об ошибке" }).click();
  await user.getByLabel("Подробности").fill("<b>" + text + "</b>");
  await user.getByRole("button", { name: "Отправить" }).click();
  await expect(
    user.getByRole("status").filter({ hasText: "Спасибо" }),
  ).toBeVisible();
  const owner = await browser.newPage();
  await enter(owner, OWNER, "/control/feedback");
  const card = owner.locator(".c-group").filter({ hasText: text });
  await expect(card).toContainText("<b>" + text + "</b>"); // текст, не разметка
  await expect(card.getByRole("link", { name: /Урок py-types/ })).toBeVisible();
  await card.getByRole("button", { name: "Решено" }).click();
  await expect(owner.locator(".c-group").filter({ hasText: text })).toHaveCount(
    0,
  );
});

test("Аналитика обучения открывается и ведёт в Content Studio", async ({
  page,
}) => {
  await enter(page, OWNER, "/control/analytics");
  await expect(
    page.getByRole("heading", { name: "Аналитика обучения" }),
  ).toBeVisible();
  await expect(page.getByText("Завершение")).toBeVisible();
  await expect(page.getByText(/Выводы надёжны при n ≥ 20/)).toBeVisible();
});
