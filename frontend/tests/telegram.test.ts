import { afterEach, describe, expect, it, vi } from "vitest";
import { announceReady, haptic, startRoute } from "../src/platform/telegram";

afterEach(() => vi.unstubAllGlobals());

describe("параметр запуска", () => {
  it.each([
    ["?startapp=lesson_py-types", "", "/theory/lesson/py-types"],
    ["?tgWebAppStartParam=subject_django", "", "/theory/subject/django"],
    [
      "",
      "#tgWebAppData=x&tgWebAppStartParam=chapter_chapter-12",
      "/theory/chapter/chapter-12",
    ],
    ["?startapp=exam", "", "/tests/config"],
    ["?startapp=mistakes", "", "/mistakes"],
  ])("%s %s → %s", (search, hash, route) => {
    expect(startRoute(search, hash)).toBe(route);
  });
  it.each([
    "",
    "?startapp=",
    "?startapp=lesson_",
    "?startapp=unknown_x",
    "?startapp=lesson_../../admin",
    "?startapp=" + "a".repeat(65),
    "?startapp=%2F%2Fevil.example",
  ])("игнорирует %s", (search) => {
    expect(startRoute(search, "")).toBeNull();
  });
});

function client(version: string) {
  const app = {
    isVersionAtLeast: (v: string) => {
      const [a, b] = v.split(".").map(Number);
      const [x, y] = version.split(".").map(Number);
      return x > a || (x === a && y >= b);
    },
    ready: vi.fn(),
    expand: vi.fn(),
    disableVerticalSwipes: vi.fn(),
    HapticFeedback: {
      selectionChanged: vi.fn(),
      notificationOccurred: vi.fn(),
    },
  };
  vi.stubGlobal("window", { Telegram: { WebApp: app } });
  return app;
}

describe("возможности клиента", () => {
  it("вне Telegram ничего не вызывает и не падает", () => {
    vi.stubGlobal("window", {});
    expect(() => announceReady()).not.toThrow();
    expect(() => haptic("success")).not.toThrow();
  });
  it("новый клиент: ready, expand и запрет свайпа закрытия", () => {
    const app = client("8.0");
    announceReady();
    expect(app.ready).toHaveBeenCalledOnce();
    expect(app.expand).toHaveBeenCalledOnce();
    expect(app.disableVerticalSwipes).toHaveBeenCalledOnce();
  });
  it("старый клиент: методы новее версии не вызываются", () => {
    const app = client("6.0");
    announceReady();
    expect(app.ready).toHaveBeenCalledOnce();
    expect(app.disableVerticalSwipes).not.toHaveBeenCalled();
    haptic("selection");
    expect(app.HapticFeedback.selectionChanged).not.toHaveBeenCalled();
  });
});
