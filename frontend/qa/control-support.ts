import { createHmac, randomBytes } from "node:crypto";
import { expect, type Page } from "@playwright/test";

const TOKEN = "424242:preview-stand-token";
export const OWNER = 7000000001;
export const MODERATOR = 7000000002;
export function initData(id: number, name = "Тест") {
  const fields: Record<string, string> = {
    user: JSON.stringify({ id, first_name: name }),
    auth_date: String(Math.floor(Date.now() / 1000)),
    query_id: randomBytes(8).toString("hex"),
  };
  const check = Object.keys(fields)
    .sort()
    .map((k) => `${k}=${fields[k]}`)
    .join("\n");
  const key = createHmac("sha256", "WebAppData").update(TOKEN).digest();
  fields.hash = createHmac("sha256", key).update(check).digest("hex");
  return new URLSearchParams(fields).toString();
}
export async function enter(page: Page, id: number, path = "/") {
  await page.route("https://telegram.org/**", (r) =>
    r.fulfill({ contentType: "text/javascript", body: "" }),
  );
  await page.goto(path + "#tgWebAppData=" + encodeURIComponent(initData(id)));
  await expect(page.locator(".glass-nav")).toBeVisible();
}
