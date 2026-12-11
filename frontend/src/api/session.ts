import { useSyncExternalStore } from "react";
import {
  hasSession,
  onRestricted,
  onUnauthorized,
  setSession,
  write,
  type Restriction,
} from "./client";
import { startInvite } from "../platform/telegram";

/** Состояние входа: backend остаётся единственным источником личности. */
export type AuthStatus =
  | "loading"
  | "ready"
  | "outside"
  | "expired"
  | "blocked"
  | "error"
  | "restricted";

const USED = "interview.init-data";
let status: AuthStatus = "loading";
const listeners = new Set<() => void>();
function set(next: AuthStatus) {
  status = next;
  listeners.forEach((f) => f());
}
const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => listeners.delete(f);
};
export const authStatus = () => status;
export const useAuthStatus = () => useSyncExternalStore(subscribe, authStatus);

/** Исходная подписанная строка запуска; initDataUnsafe не используется. */
export function launchData(): string {
  const raw = window.Telegram?.WebApp?.initData;
  if (raw) return raw;
  try {
    return (
      new URLSearchParams(location.hash.slice(1)).get("tgWebAppData") ?? ""
    );
  } catch {
    return "";
  }
}

class LoginRefused extends Error {
  constructor(
    public status: number,
    public restriction?: Restriction,
  ) {
    super("login " + status);
  }
}
/** Текущее ограничение доступа и сообщение о приглашении. */
export let restriction: Restriction | null = null;
export let inviteNote: string | null = null;
export function restrict(r: Restriction | null) {
  restriction = r;
  set(r ? "restricted" : "ready");
}
/** Текущее ограничение: новый объект — новая отрисовка экрана доступа. */
export const useRestriction = () =>
  useSyncExternalStore(subscribe, () => restriction);
onRestricted((r) => {
  if (status === "ready" || status === "restricted") restrict(r);
});

async function login(path: string, body: unknown): Promise<string> {
  const res = await fetch("/api/v1" + path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = ((await res.json()) as { detail?: unknown }).detail;
    } catch {
      detail = undefined;
    }
    throw new LoginRefused(
      res.status,
      typeof detail === "object" && detail && "access" in detail
        ? (detail as Restriction)
        : undefined,
    );
  }
  return ((await res.json()) as { access_token: string }).access_token;
}

/** Номер локального аккаунта: ?dev_account=N закрепляется за вкладкой. */
function devAccount() {
  const key = "interview.dev-account";
  const fromUrl = new URLSearchParams(location.search).get("dev_account");
  if (fromUrl) sessionStorage.setItem(key, fromUrl);
  return Number(
    sessionStorage.getItem(key) ?? import.meta.env.VITE_DEV_ACCOUNT ?? 801,
  );
}

/**
 * Получает новую сессию. Подписанная строка Telegram обменивается один раз:
 * backend отклоняет повтор, поэтому после её использования нужен новый запуск.
 */
async function exchange(): Promise<AuthStatus> {
  const raw = launchData();
  if (raw) {
    const id = new URLSearchParams(raw).get("hash") ?? raw.slice(-64);
    if (sessionStorage.getItem(USED) === id) return "expired";
    sessionStorage.setItem(USED, id);
    try {
      setSession(await login("/auth/telegram", { initData: raw }), false);
      return "ready";
    } catch (e) {
      if (!(e instanceof LoginRefused)) sessionStorage.removeItem(USED);
      throw e;
    }
  }
  // Ветка удаляется из production-сборки: import.meta.env.DEV === false.
  if (import.meta.env.DEV) {
    setSession(
      await login("/auth/dev/login", { account: devAccount() }),
      false,
    );
    return "ready";
  }
  return "outside";
}

/** Погашает приглашение из ссылки запуска один раз за запуск. */
async function redeemInvite() {
  const code = startInvite(location.search, location.hash);
  const key = "interview.invite";
  if (!code || sessionStorage.getItem(key) === code) return;
  sessionStorage.setItem(key, code);
  try {
    const r = await write<{ message: string }>("/access/redeem", "POST", {
      code,
    });
    inviteNote = r.message;
  } catch {
    inviteNote = "Приглашение недействительно, истекло или уже исчерпано.";
  }
}

function failure(e: unknown): AuthStatus {
  if (e instanceof LoginRefused && e.restriction) {
    restriction = e.restriction;
    return "restricted";
  }
  if (e instanceof LoginRefused)
    return e.status === 403
      ? "blocked"
      : e.status === 401
        ? "expired"
        : "error";
  return "error";
}

/** Восстанавливает сессию вкладки или выполняет вход при запуске. */
export async function startSession() {
  set("loading");
  if (hasSession()) {
    await redeemInvite();
    return set("ready");
  }
  try {
    const next = await exchange();
    if (next === "ready") await redeemInvite();
    set(next);
  } catch (e) {
    set(failure(e));
  }
}

onUnauthorized(async () => {
  setSession(null, false);
  try {
    const next = await exchange();
    if (next === "ready") return true;
    set(next);
  } catch (e) {
    set(failure(e));
  }
  return false;
});

/** Закрывает Mini App в Telegram или перезапускает вход в браузере. */
export function restart() {
  const app = window.Telegram?.WebApp;
  if (status === "expired" && app?.close && launchData()) app.close();
  else void startSession();
}
