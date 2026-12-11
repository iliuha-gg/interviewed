import { useEffect, type ReactNode } from "react";
import Access from "./Access";
import {
  useRestriction,
  launchData,
  restart,
  startSession,
  useAuthStatus,
  type AuthStatus,
} from "../api/session";
import { usePreferences } from "../platform/preferences";
import { useAppearance } from "../platform/telegram";
import { BrandMark, TAGLINE, Wordmark } from "../components/Brand";

const copy: Record<
  Exclude<AuthStatus, "loading" | "ready" | "restricted">,
  [string, string, string]
> = {
  outside: [
    "Откройте приложение в Telegram",
    "Вход выполняется через Telegram. Запустите Mini App из чата с ботом.",
    "Проверить снова",
  ],
  expired: [
    "Сессия завершилась",
    "Закройте Mini App и откройте его снова, чтобы войти повторно. Прогресс сохранён.",
    "Закрыть",
  ],
  blocked: [
    "Доступ ограничен",
    "Аккаунт отключён. Обратитесь в поддержку бота.",
    "Проверить снова",
  ],
  error: [
    "Не удалось войти",
    "Проверьте подключение к интернету и попробуйте ещё раз.",
    "Повторить",
  ],
};

function Screen({ status }: { status: AuthStatus }) {
  useAppearance(usePreferences());
  return (
    <main className="auth-gate narrow">
      {status === "loading" ? (
        <div className="splash" role="status" aria-label="Вход">
          <BrandMark size={56} />
          <Wordmark />
          <p>{TAGLINE}</p>
        </div>
      ) : (
        <section className="panel inset" role="alert">
          <BrandMark size={36} />
          <h1>{copy[status as keyof typeof copy][0]}</h1>
          <p>{copy[status as keyof typeof copy][1]}</p>
          <button className="outline" onClick={restart}>
            {status === "expired" && !launchData()
              ? "Войти снова"
              : copy[status as keyof typeof copy][2]}
          </button>
        </section>
      )}
    </main>
  );
}

function Restricted() {
  useAppearance(usePreferences());
  const r = useRestriction();
  return r && <Access key={r.access} r={r} />;
}

/** Показывает приложение только после проверки личности на сервере. */
export default function AuthGate({ children }: { children: ReactNode }) {
  const status = useAuthStatus();
  useEffect(() => {
    void startSession();
  }, []);
  if (status === "restricted") return <Restricted />;
  return status === "ready" ? children : <Screen status={status} />;
}
