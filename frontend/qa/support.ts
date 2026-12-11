import type { APIRequestContext, Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { basename, resolve } from "node:path";

export const SESSION = "interview.session";

/** Внешний SDK Telegram подменяется пустым: тесты не зависят от сети. */
export const offlineTelegram = (page: Page) =>
  page.route("https://telegram.org/**", (route) =>
    route.fulfill({ contentType: "text/javascript", body: "" }),
  );

/** Токен локального аккаунта изолированного стенда. */
export async function devToken(request: APIRequestContext, account = 801) {
  const reply = await request.post("/api/v1/auth/dev/login", {
    data: { account },
  });
  return (await reply.json()).access_token as string;
}

/** Отдаёт production-сборку из dist вместо dev-сервера; API идёт на стенд. */
export async function serveBuilt(page: Page) {
  await page.route("http://127.0.0.1:5173/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith("/api/")) return route.continue();
    if (path.startsWith("/assets/"))
      return route.fulfill({ path: resolve("dist/assets", basename(path)) });
    return route.fulfill({
      contentType: "text/html",
      body: await readFile("dist/index.html", "utf8"),
    });
  });
}

/** Собирает API-вызовы страницы в виде «МЕТОД путь». */
export function apiCalls(page: Page) {
  const calls: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (url.pathname.startsWith("/api/"))
      calls.push(r.method() + " " + url.pathname + url.search);
  });
  return calls;
}
