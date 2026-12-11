import {
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type * as C from "./contracts";

export const cache = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30000,
      gcTime: 180000,
      refetchOnWindowFocus: false,
      retry: (count, error) => count < 2 && transient(error),
      retryDelay: (count) => 600 * 2 ** count,
    },
    mutations: { retry: false },
  },
});
const STORE = "interview.session";
/** Токен вкладки: переживает перезагрузку, но не закрытие Mini App. */
let bearer: string | null = stored();
function stored() {
  try {
    return sessionStorage.getItem(STORE);
  } catch {
    return null;
  }
}
/** Сохраняет токен; смена личности очищает кеш, продление — нет. */
export function setSession(token: string | null, clear = true) {
  if (token === bearer) return;
  if (clear) cache.clear();
  bearer = token;
  try {
    if (token) sessionStorage.setItem(STORE, token);
    else sessionStorage.removeItem(STORE);
  } catch {
    /* хранилище недоступно: токен остаётся в памяти */
  }
}
export const hasSession = () => bearer !== null;
export type Restriction = { access: string; message: string };
let restricted: ((r: Restriction) => void) | null = null;
/** Обработчик ответа 403 с кодом ограничения доступа. */
export function onRestricted(handler: (r: Restriction) => void) {
  restricted = handler;
}
let renewal: (() => Promise<boolean>) | null = null;
let pending: Promise<boolean> | null = null;
/** Регистрирует единственный обработчик повторного входа после 401. */
export function onUnauthorized(handler: () => Promise<boolean>) {
  renewal = handler;
}
function renew() {
  pending ??= (renewal?.() ?? Promise.resolve(false)).finally(() => {
    pending = null;
  });
  return pending;
}
/** Сетевой сбой или временная недоступность сервера. */
export const transient = (e: unknown) =>
  e instanceof TypeError ||
  (e instanceof ApiError && [502, 503, 504].includes(e.status));
export class ApiError extends Error {
  constructor(
    public status: number,
    public detail?: unknown,
  ) {
    super(
      (
        {
          401: "Для продолжения войдите через Telegram.",
          403: "Доступ ограничен.",
          404: "Материал недоступен.",
          409: "Данные изменились на другом устройстве. Проверьте обновлённое состояние.",
          422: "Проверьте выбранные параметры.",
        } as Record<number, string>
      )[status] ?? "Не удалось выполнить запрос. Попробуйте ещё раз.",
    );
  }
}
export async function request<T>(
  path: string,
  signal?: AbortSignal,
  method = "GET",
  data?: unknown,
  again = true,
): Promise<T> {
  const headers = new Headers();
  const sent = bearer;
  if (sent) headers.set("Authorization", "Bearer " + sent);
  if (data !== undefined) headers.set("Content-Type", "application/json");
  const res = await fetch("/api/v1" + path, {
    method,
    signal,
    headers,
    credentials: "same-origin",
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (res.status === 401 && again) {
    // Аутентификация отклоняет запрос до обработки, поэтому повтор безопасен.
    // Параллельные 401 ждут один общий вход; новый токен уже есть — сразу повтор.
    const renewed =
      pending ?? (bearer && bearer !== sent ? Promise.resolve(true) : renew());
    if (await renewed) return request<T>(path, signal, method, data, false);
  }
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = ((await res.json()) as { detail?: unknown }).detail;
    } catch {
      detail = undefined;
    }
    // Ограничение доступа (обслуживание, заявка, блокировка): экран доступа.
    if (
      res.status === 403 &&
      typeof detail === "object" &&
      detail !== null &&
      "access" in detail
    )
      restricted?.(detail as Restriction);
    // Права могли измениться: роль перечитывается, вкладки обновятся сами.
    if (res.status === 403 && path.startsWith("/control/"))
      void cache.invalidateQueries({ queryKey: ["/control/me"] });
    throw new ApiError(res.status, detail);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}
export function useData<T>(path: string, enabled = true) {
  return useQuery({
    queryKey: [path],
    queryFn: ({ signal }) => request<T>(path, signal),
    enabled,
  });
}
export const write = <T>(
  path: string,
  method: "PUT" | "POST" | "DELETE",
  data?: unknown,
) => request<T>(path, undefined, method, data);
export function useAction<T, V>(
  fn: (args: V) => Promise<T>,
  done?: (v: T) => void,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (v) => {
      done?.(v);
      void qc.invalidateQueries({
        predicate: ({ queryKey }) => {
          const path = String(queryKey[0]);
          return (
            path === "/dashboard" ||
            path.startsWith("/statistics/") ||
            path.startsWith("/mistakes") ||
            path.startsWith("/progress/subjects") ||
            path.startsWith("/progress/chapters") ||
            path === "/quiz/attempts" ||
            path.startsWith("/quiz/attempts?")
          );
        },
      });
    },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409)
        void qc.invalidateQueries();
    },
  });
}
export const attemptPath = (id: string) =>
  "/quiz/attempts/" + encodeURIComponent(id);
export const api = {
  start: (v: C.Start) => write<C.State>("/quiz/attempts", "POST", v),
  review: (v: C.ReviewStart) => write<C.State>("/mistakes/reviews", "POST", v),
  answer: (id: string, pos: number, v: C.Answer) =>
    write<C.Confirmation>(
      attemptPath(id) + "/questions/" + pos + "/answer",
      "PUT",
      v,
    ),
  position: (id: string, v: C.Navigate) =>
    write<C.State>(attemptPath(id) + "/position", "PUT", v),
  finish: (id: string, v: C.Finish) =>
    write<C.State>(attemptPath(id) + "/complete", "POST", v),
  abandon: (id: string, v: C.Change) =>
    write<C.State>(attemptPath(id) + "/abandon", "POST", v),
  retake: (id: string, v: C.Retake) =>
    write<C.State>(attemptPath(id) + "/retake", "POST", v),
  lesson: (id: string, v: C.ReadingUpdate) =>
    write<C.LessonState>(
      "/progress/lessons/" + encodeURIComponent(id),
      "PUT",
      v,
    ),
};
export function params(
  values: Record<string, string | number | boolean | null | undefined>,
) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(values))
    if (v != null && v !== "") p.set(k, String(v));
  return p.size ? "?" + p : "";
}
/** Скачивание файла: токен в заголовке, а не в адресе ссылки. */
export async function download(path: string, name: string) {
  const res = await fetch("/api/v1" + path, {
    headers: bearer ? { Authorization: "Bearer " + bearer } : {},
  });
  if (!res.ok) throw new ApiError(res.status);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
