import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Reply = { status: number; body?: unknown };
let replies: Record<string, Reply[]>;
let calls: { url: string; body?: string; auth?: string | null }[];

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, String(v)),
    removeItem: (k: string) => void data.delete(k),
  };
}

function boot(initData = "") {
  vi.stubGlobal("window", { Telegram: { WebApp: { initData } } });
  vi.stubGlobal("location", { hash: "", search: "" });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const headers = new Headers(init.headers);
      calls.push({
        url,
        body: init.body as string | undefined,
        auth: headers.get("Authorization"),
      });
      const queue = replies[url] ?? [];
      const r = queue.length > 1 ? queue.shift()! : queue[0];
      if (!r) throw new TypeError("network");
      return new Response(
        r.status === 204 ? null : JSON.stringify(r.body ?? {}),
        {
          status: r.status,
        },
      );
    }),
  );
}

async function load() {
  vi.resetModules();
  const session = await import("../src/api/session");
  const client = await import("../src/api/client");
  return { session, client };
}

beforeEach(() => {
  replies = {};
  calls = [];
  vi.stubGlobal("sessionStorage", memoryStorage());
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const token = (t: string): Reply => ({
  status: 200,
  body: { access_token: t, token_type: "bearer" },
});
const raw = "auth_date=1&user=%7B%22id%22%3A5%7D&hash=" + "c".repeat(64);

describe("сессия Telegram", () => {
  it("отправляет исходный initData один раз и восстанавливает вкладку", async () => {
    boot(raw);
    replies["/api/v1/auth/telegram"] = [token("t1")];
    let { session } = await load();
    await session.startSession();
    expect(calls).toEqual([
      {
        url: "/api/v1/auth/telegram",
        body: JSON.stringify({ initData: raw }),
        auth: null,
      },
    ]);
    expect(sessionStorage.getItem("interview.session")).toBe("t1");
    ({ session } = await load());
    await session.startSession();
    expect(calls).toHaveLength(1);
  });

  it("не повторяет использованный initData и сообщает об истечении", async () => {
    boot(raw);
    replies["/api/v1/auth/telegram"] = [token("t1")];
    replies["/api/v1/dashboard"] = [{ status: 401 }];
    const { session, client } = await load();
    await session.startSession();
    expect(session.authStatus()).toBe("ready");
    await expect(client.write("/dashboard", "PUT", {})).rejects.toMatchObject({
      status: 401,
    });
    expect(calls.filter((c) => c.url.endsWith("/auth/telegram"))).toHaveLength(
      1,
    );
    expect(session.authStatus()).toBe("expired");
    expect(sessionStorage.getItem("interview.session")).toBeNull();
  });

  it("продлевает dev-сессию одним входом для параллельных 401", async () => {
    boot();
    sessionStorage.setItem("interview.session", "old");
    replies["/api/v1/auth/dev/login"] = [token("fresh")];
    replies["/api/v1/progress"] = [
      { status: 401 },
      { status: 200, body: { ok: 1 } },
    ];
    replies["/api/v1/dashboard"] = [
      { status: 401 },
      { status: 200, body: { ok: 2 } },
    ];
    const { session, client } = await load();
    await session.startSession();
    expect(calls).toHaveLength(0);
    const [a, b] = await Promise.all([
      client.write("/progress", "PUT", {}),
      client.write("/dashboard", "PUT", {}),
    ]);
    expect([a, b]).toEqual([{ ok: 1 }, { ok: 2 }]);
    expect(calls.filter((c) => c.url.endsWith("/dev/login"))).toHaveLength(1);
    expect(calls.filter((c) => c.auth === "Bearer fresh")).toHaveLength(2);
  });

  it("различает отключённый аккаунт и сбой сети", async () => {
    vi.stubEnv("DEV", false);
    boot(raw);
    replies["/api/v1/auth/telegram"] = [{ status: 403 }];
    let { session } = await load();
    await session.startSession();
    expect(session.authStatus()).toBe("blocked");
    // Отказ сервера расходует строку, сетевой сбой оставляет её для повтора.
    expect(sessionStorage.getItem("interview.init-data")).not.toBeNull();
    sessionStorage.removeItem("interview.init-data");
    replies["/api/v1/auth/telegram"] = [];
    ({ session } = await load());
    await session.startSession();
    expect(session.authStatus()).toBe("error");
    expect(sessionStorage.getItem("interview.init-data")).toBeNull();
  });

  it("production без Telegram сообщает о запуске вне Telegram", async () => {
    vi.stubEnv("DEV", false);
    boot();
    const { session } = await load();
    await session.startSession();
    expect(session.authStatus()).toBe("outside");
    expect(calls).toEqual([]);
  });

  it("повторяет только временные сбои", async () => {
    const { client } = await load();
    expect(client.transient(new TypeError("x"))).toBe(true);
    expect(client.transient(new client.ApiError(503))).toBe(true);
    expect(client.transient(new client.ApiError(401))).toBe(false);
    expect(client.transient(new client.ApiError(409))).toBe(false);
  });
});
