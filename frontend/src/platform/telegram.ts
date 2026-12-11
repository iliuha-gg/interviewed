import { useEffect } from "react";
import { hapticsEnabled, type Pref } from "./preferences";
type Insets = Partial<Record<"top" | "bottom" | "left" | "right", number>>;
interface WebApp {
  initData?: string;
  ready?: () => void;
  expand?: () => void;
  close?: () => void;
  version?: string;
  setHeaderColor?: (color: string) => void;
  setBackgroundColor?: (color: string) => void;
  disableVerticalSwipes?: () => void;
  colorScheme?: "light" | "dark";
  viewportHeight?: number;
  safeAreaInset?: Insets;
  contentSafeAreaInset?: Insets;
  isVersionAtLeast?: (s: string) => boolean;
  onEvent?: (event: string, f: () => void) => void;
  offEvent?: (event: string, f: () => void) => void;
  BackButton?: {
    show(): void;
    hide(): void;
    onClick(f: () => void): void;
    offClick(f: () => void): void;
  };
  HapticFeedback?: {
    selectionChanged(): void;
    notificationOccurred(type: "success" | "error"): void;
  };
}
declare global {
  interface Window {
    Telegram?: { WebApp?: WebApp };
  }
}
export function haptic(kind: "selection" | "success" | "error" = "selection") {
  const app = window.Telegram?.WebApp;
  if (!hapticsEnabled() || app?.isVersionAtLeast?.("6.1") === false) return;
  const h = app?.HapticFeedback;
  if (kind === "selection") h?.selectionChanged();
  else h?.notificationOccurred(kind);
}
const tg = () => window.Telegram?.WebApp;
/** Метод клиента, если он есть и версия Bot API его поддерживает. */
function supports(app: WebApp | undefined, version: string) {
  return !!app && app.isVersionAtLeast?.(version) !== false;
}
/** Сообщает Telegram о готовности интерфейса. Вне Telegram ничего не делает. */
export function announceReady() {
  const app = tg();
  app?.ready?.();
  app?.expand?.();
  // Вертикальный свайп иначе закрывает Mini App при прокрутке и жестах вкладок.
  if (supports(app, "7.7")) app?.disableVerticalSwipes?.();
}
const START = /^[A-Za-z0-9_-]{1,64}$/;
const TARGETS: Record<string, (id: string) => string> = {
  lesson: (id) => "/theory/lesson/" + id,
  subject: (id) => "/theory/subject/" + id,
  chapter: (id) => "/theory/chapter/" + id,
};
const PLAIN: Record<string, string> = {
  theory: "/theory",
  tests: "/tests",
  exam: "/tests/config",
  stats: "/stats",
  mistakes: "/mistakes",
  profile: "/profile",
};
/** Маршрут из параметра ссылки t.me/<bot>/<app>?startapp= или кнопки /start. */
function startParam(search: string, hash: string) {
  const query = new URLSearchParams(search);
  const launch = new URLSearchParams(hash.replace(/^#/, ""));
  const raw =
    query.get("tgWebAppStartParam") ??
    launch.get("tgWebAppStartParam") ??
    query.get("startapp");
  return raw && START.test(raw) ? raw : null;
}
/** Код приглашения из ссылки t.me/<bot>?start=invite_<код>. */
export function startInvite(search: string, hash: string): string | null {
  const raw = startParam(search, hash);
  return raw?.startsWith("invite_") ? raw.slice(7) || null : null;
}
export function startRoute(search: string, hash: string): string | null {
  const raw = startParam(search, hash);
  if (!raw) return null;
  if (raw in PLAIN) return PLAIN[raw];
  const [kind, ...rest] = raw.split("_");
  const id = rest.join("_");
  return id && TARGETS[kind] ? TARGETS[kind](id) : null;
}
let started = false;
/** Однократно отдаёт маршрут запуска; при обычном открытии — null. */
export function takeStartRoute() {
  if (started) return null;
  started = true;
  return startRoute(location.search, location.hash);
}
/** Тема, safe areas, высота окна и клавиатура. */
export function useAppearance(pref: Pref) {
  useEffect(() => {
    const app = window.Telegram?.WebApp;
    const media = matchMedia("(prefers-color-scheme:dark)");
    const doc = document.documentElement;
    const viewport = window.visualViewport;
    function update() {
      doc.dataset.appearance =
        pref.theme === "auto"
          ? (app?.colorScheme ?? (media.matches ? "dark" : "light"))
          : pref.theme;
      doc.dataset.motion = pref.motion ? "system" : "reduce";
      for (const [label, insets] of [
        ["safe-area", app?.safeAreaInset],
        ["content-safe-area", app?.contentSafeAreaInset],
      ] as const)
        for (const [k, v] of Object.entries(insets ?? {}))
          doc.style.setProperty("--tg-" + label + "-inset-" + k, v + "px");
      doc.style.setProperty(
        "--app-height",
        (app?.viewportHeight || viewport?.height || innerHeight) + "px",
      );
      doc.dataset.keyboard = String(
        !!viewport && innerHeight - viewport.height > 140,
      );
      const surface = doc.dataset.appearance === "dark" ? "#000000" : "#F5F5F7";
      document
        .querySelector('meta[name="theme-color"]')
        ?.setAttribute("content", surface);
      // Шапка и фон клиента Telegram в цвет темы приложения (hex — с 6.9).
      if (supports(app, "6.1")) app?.setBackgroundColor?.(surface);
      if (supports(app, "6.9")) app?.setHeaderColor?.(surface);
    }
    const events = [
      "themeChanged",
      "viewportChanged",
      "safeAreaChanged",
      "contentSafeAreaChanged",
    ];
    update();
    media.addEventListener("change", update);
    viewport?.addEventListener("resize", update);
    events.forEach((e) => app?.onEvent?.(e, update));
    return () => {
      media.removeEventListener("change", update);
      viewport?.removeEventListener("resize", update);
      events.forEach((e) => app?.offEvent?.(e, update));
    };
  }, [pref]);
}
export function useEnvironment(pref: Pref, back: (() => void) | null) {
  useAppearance(pref);
  useEffect(() => {
    const app = window.Telegram?.WebApp;
    if (app?.isVersionAtLeast?.("6.1") === false) return;
    const btn = app?.BackButton;
    if (back) {
      btn?.show();
      btn?.onClick(back);
    } else btn?.hide();
    return () => {
      if (back) btn?.offClick(back);
      btn?.hide();
    };
  }, [back]);
}
